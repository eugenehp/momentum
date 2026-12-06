//! The redesign, in the twin's own terms (Potsdam only; other cities pass through untouched).
//! Runs after `years`, before `tiles`:
//!
//! - buildings on land the design vacates (the worst-case flood zone; homes among forest) are
//!   marked demolished in DESIGN_YEAR, so the map sinks them when its year passes it;
//! - the new quarters are added as perimeter blocks built in DESIGN_YEAR, so they rise then.
//!
//! "Today" is the map at the current year, "Redesign" the map at DESIGN_YEAR (web/hazards.js).
//! Inputs are written by scripts/20_design.py: data/derived/design_v1_cells.bin (what happens to each
//! 50 m cell) and data/projects/design_v1.geojson (the quarters and their residents).

use crate::city::Ctx;
use crate::geom::{centroid, Proj};
use crate::model::*;
use crate::store::{for_each_chunk, Writer};
use anyhow::{bail, Context, Result};
use serde_json::Value;

pub const DESIGN_YEAR: i16 = 2031;
const CELLS: &str = "../../data/derived/design_v1_cells.bin";
const SHAPES: &str = "../../data/projects/design_v1.geojson";
/// Perimeter blocks: block side, courtyard side and street width (m).
const BLOCK: f64 = 56.0;
const COURT: f64 = 28.0;
const STREET: f64 = 14.0;
/// Floor area per resident (m²) and storey height (m).
const FLOOR_M2: f64 = 40.0;
const STOREY: f32 = 3.2;

struct Cells {
    w: usize,
    h: usize,
    west: f64,
    north: f64,
    dlon: f64,
    dlat: f64,
    v: Vec<u8>,
}

impl Cells {
    fn load(path: &std::path::Path) -> Result<Cells> {
        let b = std::fs::read(path).with_context(|| format!("{}: run scripts/20_design.py first", path.display()))?;
        if &b[..4] != b"DSG1" {
            bail!("{}: bad magic", path.display());
        }
        let u = |o: usize| u32::from_le_bytes(b[o..o + 4].try_into().unwrap()) as usize;
        let f = |o: usize| f64::from_le_bytes(b[o..o + 8].try_into().unwrap());
        let (w, h) = (u(4), u(8));
        Ok(Cells { w, h, west: f(12), north: f(20), dlon: f(28), dlat: f(36), v: b[44..44 + w * h].to_vec() })
    }
    fn at(&self, ll: [f64; 2]) -> u8 {
        let (i, j) = ((ll[0] - self.west) / self.dlon, (self.north - ll[1]) / self.dlat);
        if i < 0.0 || j < 0.0 || i as usize >= self.w || j as usize >= self.h {
            return 0;
        }
        self.v[j as usize * self.w + i as usize]
    }
}

pub fn run(ctx: &Ctx) -> Result<()> {
    if ctx.city.id != "potsdam" {
        println!("design: no redesign for {}", ctx.city.id);
        return Ok(());
    }
    let cells = Cells::load(&ctx.root_cache().join(CELLS))?;
    let shapes: Value = serde_json::from_str(&std::fs::read_to_string(ctx.root_cache().join(SHAPES))?)?;
    let proj = Proj::new(ctx.city.origin);

    // buildings on vacated land come down in DESIGN_YEAR (rewritten in place)
    let tmp = ctx.buildings().with_extension("design.tmp");
    let mut w = Writer::create(&tmp)?;
    let (mut gone, mut kept) = ([0usize; 2], 0usize);
    for_each_chunk(&ctx.buildings(), |chunk| {
        let mut out = Vec::with_capacity(chunk.len());
        for mut b in chunk {
            if b.area == "Redesign" {
                continue; // a quarter from an earlier run: added again below
            }
            b.demolished = 0;
            // a building with any corner on the vacated flood plain comes down too, so the twin's
            // own reading of the zone (by footprint centroid, after simplification) agrees
            let on_flood = b.parts.iter().flatten().flatten().any(|&p| cells.at(p) == 1);
            match if on_flood { 1 } else { cells.at(centroid(&b.parts)) } {
                c @ (1 | 2) => {
                    b.demolished = DESIGN_YEAR;
                    gone[c as usize - 1] += 1;
                }
                _ => kept += 1,
            }
            out.push(b);
        }
        w.extend(out)
    })?;

    // the quarters: a grid of perimeter blocks inside each quarter's outline, tall enough for its people
    let mut added = 0usize;
    for f in shapes["features"].as_array().into_iter().flatten().filter(|f| f["properties"]["kind"] == "new quarter") {
        let id = f["properties"]["id"].as_str().or(f["id"].as_str()).unwrap_or("quarter").to_string();
        let residents = f["properties"]["residents"].as_f64().unwrap_or(0.0);
        let rings: Vec<Vec<[f64; 2]>> = outer_rings(&f["geometry"]).into_iter().map(|r| r.iter().map(|&ll| proj.fwd(ll)).collect()).collect();
        let (mut lo, mut hi) = ([f64::MAX; 2], [f64::MIN; 2]);
        for p in rings.iter().flatten() {
            lo = [lo[0].min(p[0]), lo[1].min(p[1])];
            hi = [hi[0].max(p[0]), hi[1].max(p[1])];
        }
        let inside = |p: [f64; 2]| rings.iter().any(|r| crate::geom::in_ring(p, r));
        let pitch = BLOCK + STREET;
        let mut blocks = Vec::new();
        let mut z = lo[1] + STREET / 2.0;
        while z + BLOCK <= hi[1] {
            let mut x = lo[0] + STREET / 2.0;
            while x + BLOCK <= hi[0] {
                let corners = [[x, z], [x + BLOCK, z], [x + BLOCK, z + BLOCK], [x, z + BLOCK]];
                if corners.iter().all(|&p| inside(p)) {
                    blocks.push([x, z]);
                }
                x += pitch;
            }
            z += pitch;
        }
        if blocks.is_empty() {
            println!("  {id}: no whole block fits; skipped");
            continue;
        }
        let footprint = BLOCK * BLOCK - COURT * COURT;
        let floors = ((residents * FLOOR_M2) / (footprint * blocks.len() as f64)).ceil().clamp(3.0, 12.0) as u8;
        let c = (BLOCK - COURT) / 2.0;
        for (k, [x, z]) in blocks.into_iter().enumerate() {
            let ring = |a: [f64; 2], s: f64| -> Vec<[f64; 2]> {
                [[a[0], a[1]], [a[0] + s, a[1]], [a[0] + s, a[1] + s], [a[0], a[1] + s]].iter().map(|&p| proj.inv(p)).collect()
            };
            let mut b = Building {
                dataset: S_DEFAULT,
                src_id: format!("design:{id}:{k}"),
                parts: vec![vec![ring([x, z], BLOCK), ring([x + c, z + c], COURT)]],
                footprint_src: S_DEFAULT,
                height_default: floors as f32 * STOREY,
                use_class: USE_RESIDENTIAL,
                use_def: format!("new quarter {id}: perimeter block, {floors} storeys"),
                area: "Redesign".into(),
                ..Default::default()
            };
            b.year = DESIGN_YEAR;
            b.period = period_of(ctx.city.periods, DESIGN_YEAR);
            b.year_src = S_DEFAULT;
            b.height = floors as f32 * STOREY;
            b.height_src = H_FLOORS;
            b.height_from = S_DEFAULT;
            b.floors = floors;
            w.push(b)?;
            added += 1;
        }
    }
    let n = w.finish()?;
    std::fs::rename(&tmp, ctx.buildings())?;
    println!(
        "design: {} buildings come down in {DESIGN_YEAR} (flood zone {}, among forest {}), {kept} stay, {added} new blocks; {n} in all",
        gone[0] + gone[1],
        gone[0],
        gone[1]
    );
    Ok(())
}

/// Outer rings of a GeoJSON Polygon / MultiPolygon (holes are left out: blocks avoid them anyway
/// only if they fall outside every outer ring, which is good enough for the quarters' small courts).
fn outer_rings(g: &Value) -> Vec<Vec<[f64; 2]>> {
    let ring = |r: &Value| -> Vec<[f64; 2]> { r.as_array().into_iter().flatten().filter_map(|c| Some([c[0].as_f64()?, c[1].as_f64()?])).collect() };
    match g["type"].as_str() {
        Some("Polygon") => g["coordinates"].as_array().and_then(|p| p.first()).map(ring).into_iter().collect(),
        Some("MultiPolygon") => g["coordinates"].as_array().into_iter().flatten().filter_map(|p| p.as_array()?.first().map(ring)).collect(),
        _ => vec![],
    }
}
