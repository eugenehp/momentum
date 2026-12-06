//! The redesign, in the twin's own terms (Potsdam only; other cities pass through untouched).
//! Runs after `years`, before `tiles`:
//!
//! - buildings on land the design vacates (the worst-case flood zone; wildfire-zone homes) are
//!   marked demolished in DESIGN_YEAR, so the map sinks them when its year passes it;
//! - the new quarters are added as perimeter blocks built in DESIGN_YEAR, so they rise then.
//!
//! "Today" is the map at the current year, "Redesign" the map at DESIGN_YEAR (web/hazards.js).
//! Inputs are written by scripts/21_design_hex.py (the redesign on H3 hexes): data/derived/design_v2_cells.bin
//! (what happens to each 50 m cell) and data/projects/design_v2_hexes.geojson (each quarter hex and its residents).

use crate::city::Ctx;
use crate::geom::{centroid, Proj};
use crate::model::*;
use crate::store::{for_each_chunk, Writer};
use anyhow::{bail, Context, Result};
use serde_json::Value;

pub const DESIGN_YEAR: i16 = 2031;
pub(crate) const CELLS: &str = "../../data/derived/design_v2_cells.bin";
const SHAPES: &str = "../../data/projects/design_v2_hexes.geojson";
/// Hexagonal perimeter blocks: street width between blocks and depth of the building ring (m), as
/// Berlin's perimeter blocks have them (a 12-15 m deep ring round a large courtyard).
const STREET: f64 = 14.0;
const DEPTH: f64 = 14.0;
/// Floor area per resident (m²) and storey height (m).
const FLOOR_M2: f64 = 40.0;
const STOREY: f32 = 3.2;

pub(crate) struct Cells {
    w: usize,
    h: usize,
    west: f64,
    north: f64,
    dlon: f64,
    dlat: f64,
    v: Vec<u8>,
}

impl Cells {
    pub(crate) fn load(path: &std::path::Path) -> Result<Cells> {
        let b = std::fs::read(path).with_context(|| format!("{}: run scripts/20_design.py first", path.display()))?;
        if &b[..4] != b"DSG1" {
            bail!("{}: bad magic", path.display());
        }
        let u = |o: usize| u32::from_le_bytes(b[o..o + 4].try_into().unwrap()) as usize;
        let f = |o: usize| f64::from_le_bytes(b[o..o + 8].try_into().unwrap());
        let (w, h) = (u(4), u(8));
        Ok(Cells { w, h, west: f(12), north: f(20), dlon: f(28), dlat: f(36), v: b[44..44 + w * h].to_vec() })
    }
    pub(crate) fn at(&self, ll: [f64; 2]) -> u8 {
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

    // the quarters, hex by hex: each H3 hex of a quarter is one hexagonal perimeter block round a
    // hexagonal courtyard, with a street ring between blocks, tall enough for that hex's residents
    let mut added = 0usize;
    for f in shapes["features"].as_array().into_iter().flatten() {
        let h3 = f["properties"]["h3"].as_str().unwrap_or("hex").to_string();
        let quarter = f["properties"]["quarter"].as_str().unwrap_or("quarter").to_string();
        let residents = f["properties"]["residents"].as_f64().unwrap_or(0.0);
        let Some(hex) = outer_rings(&f["geometry"]).into_iter().next() else { continue };
        let hex: Vec<[f64; 2]> = hex.iter().map(|&ll| proj.fwd(ll)).take(6).collect();
        if hex.len() < 6 {
            continue;
        }
        let c = [hex.iter().map(|p| p[0]).sum::<f64>() / 6.0, hex.iter().map(|p| p[1]).sum::<f64>() / 6.0];
        let radius = hex.iter().map(|p| ((p[0] - c[0]).powi(2) + (p[1] - c[1]).powi(2)).sqrt()).sum::<f64>() / 6.0;
        let scaled = |k: f64| -> Vec<[f64; 2]> { hex.iter().map(|p| proj.inv([c[0] + (p[0] - c[0]) * k, c[1] + (p[1] - c[1]) * k])).collect() };
        // the ring's depth is measured across its sides (apothem), so the corners step in by DEPTH / cos 30°
        let outer = (radius - STREET / 2.0) / radius;
        let court = ((radius * outer - DEPTH / (3f64.sqrt() / 2.0)) / (radius * outer)).max(0.2);
        let area = |k: f64| 1.5 * 3f64.sqrt() * (radius * k).powi(2);
        let footprint = area(outer) - area(outer * court);
        let floors = ((residents * FLOOR_M2) / footprint).ceil().clamp(3.0, 12.0) as u8;
        let mut b = Building {
            dataset: S_DEFAULT,
            src_id: format!("design:{quarter}:{h3}"),
            parts: vec![vec![scaled(outer), scaled(outer * court)]],
            footprint_src: S_DEFAULT,
            height_default: floors as f32 * STOREY,
            use_class: USE_RESIDENTIAL,
            use_def: format!("new {quarter}, H3 {h3}: hexagonal block, {floors} storeys"),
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
    let n = w.finish()?;
    std::fs::rename(&tmp, ctx.buildings())?;
    println!(
        "design: {} buildings come down in {DESIGN_YEAR} (flood zone {}, wildfire zone {}), {kept} stay, {added} new blocks; {n} in all",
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
