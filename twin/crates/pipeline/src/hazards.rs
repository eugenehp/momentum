//! The hazard twin's data, from PangeAI exports kept in the hackathon repo
//! (`data/raw/grids/*.tif`, `data/raw/features/*.geojson`; receipts in
//! `log/calls.jsonl`). Writes:
//!
//! - generated occupancy layers (`layers/<city>/*.json`): one category per
//!   scenario class, so the browser's layer palette can colour any scenario,
//!   and card entries with each building's depths and receipts;
//! - `web/data/<city>/hazards.json` + `hazards.bin`: a per-building table
//!   (estimated residents, floor area, hazard values, every other PangeAI value
//!   at the building), the scenario definitions and the infrastructure's
//!   exposure, from which the browser computes each scenario's impact;
//! - `web/data/<city>/infra_<kind>.bin`: infrastructure drawn on the ground
//!   (SFL1 triangles, like land / water / parks).
//!
//! Zone rules follow PangeAI `list_layers` (call a453cb4bd9b84973):
//!   flood_river: depth > 0 and not permanent water (the `flood_river:in_zone` band)
//!   wildfire:    WUI class 1-4, or burned 2017-2024 (the `wildfire:in_zone` band)
//! A building counts as in a zone when at least half of its 50 m cell is. The
//! 1-in-100 and 1-in-10 floods have no zone band: a building is in them when it
//! is in the 1-in-500 zone and the depth there is over 0.
//!
//! Heat is not a zone (Potsdam has 10 hot days a year, under the 30-day rule)
//! and the toolkit's street-level heat is not live yet, so heat is a proxy from
//! ESA WorldCover shares over a 150 m window:
//!   heat = sealed x (1 - cooling)
//!   sealed  = built-up + bare
//!   cooling = trees + water + 0.5 x (shrubland + grassland + cropland + wetland), at most 1
//!
//! Residents are estimated per building: each 50 m cell's 2025 population
//! (GHSL) is shared among the buildings whose centroid is in it, by floor area
//! weighted by use. The judged counts are check_city's, at 100 m.

use crate::city::Ctx;
use crate::geom::Proj;
use crate::layers::{cat, load_buildings, Category, Item, Layer};
use anyhow::{bail, Context, Result};
use byteorder::{WriteBytesExt, LE};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::{Path, PathBuf};

const GRIDS: &str = "../../data/raw/grids";
const FEATURES: &str = "../../data/raw/features";

/// PangeAI receipts.
const RULES_CALL: &str = "a453cb4bd9b84973";
const CHECK_CALL: &str = "a1064478d4cc99c9";
const HAZARDS_CALL: &str = "3006536abf963ada";
const LANDCOVER_CALL: &str = "38180474ecad2fd5";
const CONTEXT_CALL: &str = "7c8cc0f11d6ada25";
const ENERGY_CALL: &str = "8226f15d36a4e2ca";
const HEAT_CALL: &str = "ceb76eb93d0a927a";
const FEATURE_CALLS: &[(&str, &str)] = &[
    ("substations", "655b43f5b4f678ce"),
    ("power_lines", "107352c4b77c0dd6"),
    ("power_plants", "4931421354de0439"),
    ("railways", "885546ad4f9a7c0a"),
    ("waterways", "b3c53c99f3b28a19"),
    ("protected_areas", "2328ac5484a4d0f5"),
];

/// Share of a cell in the zone for a building in it to count.
const IN_ZONE: f32 = 0.5;
/// Heat proxy classes (0..1).
const HOT: f32 = 0.6;
const WARM: f32 = 0.35;
/// Flood depth classes (m).
const DEEP: f32 = 2.0;
const MID: f32 = 0.5;

const WUI: &[(&str, &str, &str, &str)] = &[
    ("intermix_forest", "wildfire:WUI intermix, forest/shrubland/wetland", "Homes among forest", "#9b1c1c"),
    ("interface_forest", "wildfire:WUI interface, forest/shrubland/wetland", "Homes next to forest", "#e0532b"),
    ("intermix_grass", "wildfire:WUI intermix, grassland", "Homes among grassland", "#c9822b"),
    ("interface_grass", "wildfire:WUI interface, grassland", "Homes next to grassland", "#f2b134"),
];

struct Grid {
    w: usize,
    h: usize,
    spp: usize,
    tie: [f64; 2],
    scale: [f64; 2],
    px: Vec<f32>,
    bands: HashMap<String, usize>,
}

impl Grid {
    fn load(path: &Path) -> Result<Grid> {
        let mut dec = tiff::decoder::Decoder::new(std::io::BufReader::new(std::fs::File::open(path)?))?
            .with_limits(tiff::decoder::Limits::unlimited());
        let (w, h) = dec.dimensions()?;
        let scale = dec.get_tag_f64_vec(tiff::tags::Tag::Unknown(33550))?;
        let tie = dec.get_tag_f64_vec(tiff::tags::Tag::Unknown(33922))?;
        let meta = dec.get_tag_ascii_string(tiff::tags::Tag::Unknown(42112)).context("no GDAL band names")?;
        let re = regex::Regex::new(r#"<Item name="DESCRIPTION" sample="(\d+)"[^>]*>([^<]+)</Item>"#)?;
        let bands: HashMap<String, usize> = re.captures_iter(&meta).map(|c| (c[2].to_string(), c[1].parse().unwrap())).collect();
        let px = match dec.read_image()? {
            tiff::decoder::DecodingResult::F32(v) => v,
            _ => bail!("{}: expected F32 bands", path.display()),
        };
        let (w, h) = (w as usize, h as usize);
        let spp = px.len() / (w * h);
        Ok(Grid { w, h, spp, tie: [tie[3], tie[4]], scale: [scale[0], scale[1]], px, bands })
    }
    fn band(&self, name: &str) -> Result<usize> {
        self.bands.get(name).copied().with_context(|| format!("band {name:?} not in the export"))
    }
    fn cell(&self, ll: [f64; 2]) -> Option<usize> {
        let (i, j) = ((ll[0] - self.tie[0]) / self.scale[0], (self.tie[1] - ll[1]) / self.scale[1]);
        (i >= 0.0 && j >= 0.0 && (i as usize) < self.w && (j as usize) < self.h).then(|| j as usize * self.w + i as usize)
    }
    /// Value of band `b` at lon/lat; None outside the grid or nodata.
    fn at(&self, b: usize, ll: [f64; 2]) -> Option<f32> {
        let v = self.px[self.cell(ll)? * self.spp + b];
        v.is_finite().then_some(v)
    }
    fn at0(&self, b: usize, ll: [f64; 2]) -> f32 {
        self.at(b, ll).unwrap_or(0.0)
    }
    /// Mean of band `b` over the 3x3 cells around lon/lat (nodata skipped).
    fn around(&self, b: usize, ll: [f64; 2]) -> Option<f32> {
        let (mut sum, mut n) = (0.0, 0);
        for dj in -1..=1 {
            for di in -1..=1 {
                if let Some(v) = self.at(b, [ll[0] + di as f64 * self.scale[0], ll[1] + dj as f64 * self.scale[1]]) {
                    sum += v;
                    n += 1;
                }
            }
        }
        (n > 0).then(|| sum / n as f32)
    }
}

/// The four exports, with the bands every reading needs.
struct Data {
    hz: Grid,
    lc: Grid,
    cx: Grid,
    en: Grid,
    d500: usize,
    z500: usize,
    d100: usize,
    d10: usize,
    wzone: usize,
    wui: Vec<usize>,
    lc_sealed: [usize; 2],
    lc_cool: [usize; 2],
    lc_veg: [usize; 4],
}

impl Data {
    fn load(ctx: &Ctx) -> Result<Data> {
        let dir = ctx.root_cache().join(GRIDS);
        let load = |f: &str| Grid::load(&dir.join(f)).with_context(|| format!("read {}", dir.join(f).display()));
        let (hz, lc, cx, en) = (load("hazards_50m.tif")?, load("landcover_50m.tif")?, load("context_50m.tif")?, load("energy_climate_50m.tif")?);
        let l = |n: &str| lc.band(&format!("land_cover:{n}"));
        Ok(Data {
            d500: hz.band("flood_river")?,
            z500: hz.band("flood_river:in_zone")?,
            d100: hz.band("flood_river_rp100")?,
            d10: hz.band("flood_river_rp10")?,
            wzone: hz.band("wildfire:in_zone")?,
            wui: WUI.iter().map(|c| hz.band(c.1)).collect::<Result<_>>()?,
            lc_sealed: [l("built-up")?, l("bare")?],
            lc_cool: [l("tree cover")?, l("water")?],
            lc_veg: [l("shrubland")?, l("grassland")?, l("cropland")?, l("wetland")?],
            hz,
            lc,
            cx,
            en,
        })
    }
    /// Flood depths [1-in-10, 1-in-100, 1-in-500] where the 1-in-500 zone holds, else None.
    fn flood(&self, ll: [f64; 2]) -> Option<[f32; 3]> {
        (self.hz.at0(self.z500, ll) >= IN_ZONE).then(|| [self.hz.at0(self.d10, ll), self.hz.at0(self.d100, ll), self.hz.at0(self.d500, ll)])
    }
    /// Most common WUI class (index into WUI; WUI.len() = burned only) where the zone holds.
    fn wildfire(&self, ll: [f64; 2]) -> Option<usize> {
        if self.hz.at0(self.wzone, ll) < IN_ZONE {
            return None;
        }
        let (k, best) = self.wui.iter().enumerate().fold((WUI.len(), 0.0f32), |a, (k, &b)| {
            let s = self.hz.at0(b, ll);
            if s > a.1 { (k, s) } else { a }
        });
        Some(if best > 0.0 { k } else { WUI.len() })
    }
    fn heat(&self, ll: [f64; 2]) -> f32 {
        let a = |k: usize| self.lc.around(k, ll).unwrap_or(0.0);
        let sealed: f32 = self.lc_sealed.iter().map(|&k| a(k)).sum();
        let cooling = (self.lc_cool.iter().map(|&k| a(k)).sum::<f32>() + 0.5 * self.lc_veg.iter().map(|&k| a(k)).sum::<f32>()).min(1.0);
        (sealed * (1.0 - cooling)).clamp(0.0, 1.0)
    }
}

fn depth_class(d: f32) -> &'static str {
    if d >= DEEP { "deep" } else if d >= MID { "mid" } else { "shallow" }
}

/// Scenario keys, in the order the browser and the infrastructure exposure use.
const SCENARIOS: &[&str] = &["flood10", "flood100", "flood500", "wildfire", "heat"];

/// Which scenarios hit a point (heat counts from WARM).
fn hits(d: &Data, ll: [f64; 2]) -> [bool; 5] {
    let f = d.flood(ll);
    let fl = |i: usize| f.is_some_and(|f| f[i] > 0.0);
    [fl(0), fl(1), f.is_some(), d.wildfire(ll).is_some(), d.heat(ll) >= WARM]
}

pub fn generate(ctx: &Ctx, dir: &Path) -> Result<()> {
    let d = Data::load(ctx)?;
    let (bs, _) = load_buildings(ctx)?;
    let proj = Proj::new(ctx.city.origin);
    let lls: Vec<[f64; 2]> = bs.iter().map(|b| proj.inv(b.c)).collect();
    let nb = bs.len();
    println!("hazards: {nb} buildings; grids {}x{}", d.hz.w, d.hz.h);

    // ---- residents: each cell's people shared by weighted floor area
    let pop = d.cx.band("population")?;
    let floor_m2: Vec<f32> = bs.iter().map(|b| footprint_m2(&b.rings) as f32 * b.floors.max(1) as f32).collect();
    let weight = |u: u8| match u {
        crate::model::USE_RESIDENTIAL | crate::model::USE_MIXED => 1.0,
        crate::model::USE_OTHER => 0.7,
        _ => 0.1,
    };
    // the redesign's new blocks (built in DESIGN_YEAR) house nobody today
    let new_block = |b: &crate::layers::Bldg| b.year == crate::design::DESIGN_YEAR;
    let mut cell_w: HashMap<usize, f32> = HashMap::new();
    for (i, b) in bs.iter().enumerate() {
        if let (Some(c), false) = (d.cx.cell(lls[i]), new_block(b)) {
            *cell_w.entry(c).or_default() += floor_m2[i] * weight(b.use_);
        }
    }
    // People in a cell with no building centroid (GHSL's 100 m grid against our 50 m one) go to the
    // nearest ring of cells that has buildings, up to 3 cells (150 m) away, by the same weights.
    let mut cell_pop: HashMap<usize, f32> = HashMap::new();
    for c in 0..d.cx.w * d.cx.h {
        let p = d.cx.px[c * d.cx.spp + pop];
        if !p.is_finite() || p <= 0.0 {
            continue;
        }
        if cell_w.get(&c).is_some_and(|&w| w > 0.0) {
            *cell_pop.entry(c).or_default() += p;
            continue;
        }
        let (ci, cj) = ((c % d.cx.w) as i64, (c / d.cx.w) as i64);
        for r in 1..=3i64 {
            let ring: Vec<usize> = (-r..=r)
                .flat_map(|dj| (-r..=r).map(move |di| (di, dj)))
                .filter(|(di, dj)| di.abs().max(dj.abs()) == r)
                .filter_map(|(di, dj)| {
                    let (i, j) = (ci + di, cj + dj);
                    (i >= 0 && j >= 0 && (i as usize) < d.cx.w && (j as usize) < d.cx.h).then(|| j as usize * d.cx.w + i as usize)
                })
                .filter(|k| cell_w.contains_key(k))
                .collect();
            let wsum: f32 = ring.iter().map(|k| cell_w[k]).sum();
            if wsum > 0.0 {
                for k in ring {
                    *cell_pop.entry(k).or_default() += p * cell_w[&k] / wsum;
                }
                break;
            }
        }
    }
    let residents: Vec<f32> = bs
        .iter()
        .enumerate()
        .map(|(i, b)| {
            let Some(c) = d.cx.cell(lls[i]) else { return 0.0 };
            let (p, w) = (cell_pop.get(&c).copied().unwrap_or(0.0), cell_w.get(&c).copied().unwrap_or(0.0));
            if w > 0.0 && !new_block(b) { p * floor_m2[i] * weight(b.use_) / w } else { 0.0 }
        })
        .collect();
    let total_pop: f64 = (0..d.cx.w * d.cx.h).map(|c| d.cx.px[c * d.cx.spp + pop]).filter(|v| v.is_finite()).map(|v| v as f64).sum();
    let placed: f64 = residents.iter().map(|&r| r as f64).sum();
    println!("  residents: {placed:.0} placed in buildings of {total_pop:.0} in the grid ({:.1}% more than 150 m from any building)", 100.0 * (1.0 - placed / total_pop));

    // ---- per-building hazard readings
    let flood: Vec<Option<[f32; 3]>> = lls.iter().map(|&ll| d.flood(ll)).collect();
    let wild: Vec<Option<usize>> = lls.iter().map(|&ll| d.wildfire(ll)).collect();
    let heat: Vec<f32> = lls.iter().map(|&ll| d.heat(ll)).collect();

    // ---- layers: one per scenario, plus the multi-hazard count
    let flood_cats = |p: &str| {
        vec![
            cat(&format!("{p}_deep"), "Over 2 m: upper floors", "#5a0f8a", None),
            cat(&format!("{p}_mid"), "0.5-2 m: ground floor", "#c2187a", None),
            cat(&format!("{p}_shallow"), "Under 0.5 m: at the door", "#ff9fc8", None),
        ]
    };
    for (k, (id, name, rp)) in [("flood10", "River flood, 1-in-10 years", "10"), ("flood100", "River flood, 1-in-100 years", "100"), ("flood500", "River flood, 1-in-500 years (worst case)", "500")]
        .into_iter()
        .enumerate()
    {
        // one card item per building, only in the worst-case layer (it carries all three depths)
        let mut groups: HashMap<&str, Vec<u32>> = HashMap::new();
        let mut items = Vec::new();
        for (g, f) in flood.iter().enumerate() {
            let Some(f) = f else { continue };
            if k < 2 && f[k] <= 0.0 {
                continue;
            }
            let c = depth_class(f[k]);
            if k == 2 {
                items.push(Item {
                    name: format!("Worst-case river flood: {:.1} m deep", f[2]),
                    category: format!("{id}_{c}"),
                    role: "other".into(),
                    loc: json!({ "gid": g }),
                    note: Some(format!(
                        "Mean depth in its 50 m cell: 1-in-500 years {:.2} m, 1-in-100 years {:.2} m, 1-in-10 years {:.2} m. \
                         JRC GloFAS v2.1 via PangeAI export_grid {HAZARDS_CALL}.",
                        f[2], f[1], f[0]
                    )),
                    source: "pangeai".into(),
                    ..Default::default()
                });
            } else {
                groups.entry(c).or_default().push(g as u32);
            }
        }
        if k < 2 {
            let cats: Vec<Category> = flood_cats(id);
            let keyed: HashMap<&str, Vec<u32>> = cats
                .iter()
                .filter_map(|c| Some((c.id.as_str(), groups.remove(c.id.rsplit('_').next()?)?)))
                .collect();
            items = group_items(&keyed, &cats, &format!("River flood 1-in-{rp}"), &format!("JRC GloFAS v2.1 via PangeAI export_grid {HAZARDS_CALL}."));
        }
        write(dir, layer(id, name, &format!("Buildings the 1-in-{rp}-year river flood reaches, by its depth there. Zone rule from list_layers {RULES_CALL}."), "JRC global river flood hazard v2.1 (CC BY 4.0) via PangeAI", flood_cats(id), items))?;
    }

    let mut wcats: Vec<Category> = WUI.iter().map(|c| cat(c.0, c.2, c.3, None)).collect();
    wcats.push(cat("burned", "Burned 2017-2024", "#4a1010", None));
    let mut wgroups: HashMap<&str, Vec<u32>> = HashMap::new();
    for (g, w) in wild.iter().enumerate() {
        if let Some(k) = w {
            wgroups.entry(if *k < WUI.len() { WUI[*k].0 } else { "burned" }).or_default().push(g as u32);
        }
    }
    let witems = group_items(&wgroups, &wcats, "Wildfire zone", &format!("The most common wildland-urban interface class in its 50 m cell. Global WUI 2020 and NASA MODIS burns 2017-2024 via PangeAI export_grid {HAZARDS_CALL}."));
    write(dir, layer("wildfire", "Wildfire", &format!("Buildings where homes meet wildland (Global WUI 2020) or land burned in 2017-2024. Zone rule from list_layers {RULES_CALL}."), "Global WUI 2020 (Schug et al., CC BY 4.0); NASA MODIS MCD64A1 (CC0); via PangeAI", wcats, witems))?;

    let hcats = vec![cat("hot", "Hot spot: sealed, no shade or water", "#b2182b", None), cat("warm", "Warm: mostly sealed", "#f4a582", None)];
    let mut hgroups: HashMap<&str, Vec<u32>> = HashMap::new();
    for (g, &h) in heat.iter().enumerate() {
        if h >= HOT {
            hgroups.entry("hot").or_default().push(g as u32);
        } else if h >= WARM {
            hgroups.entry("warm").or_default().push(g as u32);
        }
    }
    let hitems = group_items(&hgroups, &hcats, "Heat", &format!(
        "Heat-risk proxy over a 150 m window: sealed ground times what is not cooled by trees, water or half-weighted other vegetation. \
         ESA WorldCover 2021 via PangeAI export_grid {LANDCOVER_CALL}. Regionally, 2041-2060 (SSP5-8.5): 10 days a year above 35 C, \
         606 cooling degree days (read_sites {HEAT_CALL})."
    ));
    write(dir, layer("heat", "Heat (proxy)", &format!("Where summer heat builds up: sealed ground with little shade or water nearby. Not a scored zone (under the 30 hot days rule). Land cover from export_grid {LANDCOVER_CALL}."), "ESA WorldCover 2021 v200 (CC BY 4.0) via PangeAI", hcats, hitems))?;

    let mcats = vec![
        cat("multi3", "All three: flood, wildfire and heat", "#3d0a4f", None),
        cat("multi2", "Two hazards", "#8e44ad", None),
        cat("multi1", "One hazard", "#d7b5e6", None),
    ];
    let mut mgroups: HashMap<&str, Vec<u32>> = HashMap::new();
    for g in 0..nb {
        let n = flood[g].is_some() as usize + wild[g].is_some() as usize + (heat[g] >= WARM) as usize;
        if n > 0 {
            mgroups.entry(["", "multi1", "multi2", "multi3"][n]).or_default().push(g as u32);
        }
    }
    let mitems = group_items(&mgroups, &mcats, "All hazards", "Worst-case river flood, wildfire zone and heat (warm or hot), counted together.");
    write(dir, layer("multi", "All hazards at once", "How many of the three hazards reach each building in the worst case.", "via PangeAI", mcats, mitems))?;

    // ---- per-building table for the browser
    let mut cols: Vec<(Value, Vec<f32>)> = Vec::new();
    let mut col = |id: &str, name: &str, unit: &str, digits: u8, call: &str, v: Vec<f32>| {
        cols.push((json!({ "id": id, "name": name, "unit": unit, "digits": digits, "call": call }), v));
    };
    col("residents", "Residents (est.)", "people", 0, CONTEXT_CALL, residents.clone());
    col("floor_m2", "Floor area", "m²", 0, "", floor_m2.clone());
    // the ground floor's area: flood depth-damage values are per m² of footprint (web/damage.js)
    col("footprint_m2", "Footprint", "m²", 0, "", bs.iter().map(|b| footprint_m2(&b.rings) as f32).collect());
    // the redesign: 0 stays, 1 comes down (vacated land), 2 a new quarter's block; its residents are
    // today's, minus those who move, who live in the new blocks (shared by floor area)
    let design: Vec<f32> = bs.iter().map(|b| if new_block(b) { 2.0 } else if b.demolished == crate::design::DESIGN_YEAR { 1.0 } else { 0.0 }).collect();
    let movers: f32 = residents.iter().zip(&design).filter(|(_, &k)| k == 1.0).map(|(r, _)| r).sum();
    let new_floor: f32 = floor_m2.iter().zip(&design).filter(|(_, &k)| k == 2.0).map(|(f, _)| f).sum();
    let residents_design: Vec<f32> = (0..nb)
        .map(|g| match design[g] as u8 {
            1 => 0.0,
            2 => movers * floor_m2[g] / new_floor.max(1.0),
            _ => residents[g],
        })
        .collect();
    println!("  redesign: {movers:.0} residents move into {} new blocks", design.iter().filter(|&&k| k == 2.0).count());
    col("design", "Redesign", "class", 0, "", design);
    col("residents_design", "Residents after the redesign (est.)", "people", 0, CONTEXT_CALL, residents_design);
    for (k, rp) in ["10", "100", "500"].iter().enumerate() {
        col(&format!("flood{rp}"), &format!("Flood depth, 1-in-{rp} years"), "m", 2, HAZARDS_CALL, flood.iter().map(|f| f.map_or(0.0, |f| f[k])).collect());
    }
    col("flood_zone", "In the worst-case flood zone", "bool", 0, HAZARDS_CALL, flood.iter().map(|f| f.is_some() as u8 as f32).collect());
    col("wildfire", "Wildfire zone class", "class", 0, HAZARDS_CALL, wild.iter().map(|w| w.map_or(-1.0, |k| k as f32)).collect());
    col("heat", "Heat proxy", "0-1", 2, LANDCOVER_CALL, heat.clone());
    // (grid, band, name, unit, digits, receipt, kind: 1 value, -1 per-cell sum -> per ha, -2 m² per cell -> %)
    let ctx_cols: &[(&Grid, &str, &str, &str, u8, &str, i8)] = &[
        (&d.cx, "population", "Population density", "people/ha", 0, CONTEXT_CALL, -1),
        (&d.cx, "built_surface", "Built-up surface", "%", 0, CONTEXT_CALL, -2),
        (&d.cx, "tree_height", "Tree canopy height", "m", 1, CONTEXT_CALL, 1),
        (&d.cx, "greenness", "Greenness (NDVI)", "", 2, CONTEXT_CALL, 1),
        (&d.cx, "water_occurrence", "Surface water, 1984-2021", "% of months", 0, CONTEXT_CALL, 1),
        (&d.cx, "elevation", "Elevation", "m", 0, CONTEXT_CALL, 1),
        (&d.cx, "slope", "Slope", "°", 1, CONTEXT_CALL, 1),
        (&d.cx, "biomass", "Biomass carbon", "t C/ha", 0, CONTEXT_CALL, -1),
        (&d.en, "solar_pvout", "Solar yield", "kWh/kWp/day", 2, ENERGY_CALL, 1),
        (&d.en, "solar_ghi", "Sunshine (GHI)", "kWh/m²/day", 2, ENERGY_CALL, 1),
        (&d.en, "wind_speed_100m", "Wind at 100 m", "m/s", 1, ENERGY_CALL, 1),
        (&d.en, "wind_power_100m", "Wind power at 100 m", "W/m²", 0, ENERGY_CALL, 1),
        (&d.en, "cooling_degree_days", "Cooling demand 2041-2060", "degree days", 0, ENERGY_CALL, 1),
        (&d.en, "hot_days", "Days above 35 °C, 2041-2060", "days/yr", 0, ENERGY_CALL, 1),
        (&d.en, "quake_pga", "Quake shaking (475 y)", "g", 3, ENERGY_CALL, 1),
        (&d.en, "landslide:in_zone", "Landslide zone", "share", 2, ENERGY_CALL, 1),
        (&d.en, "liquefaction:in_zone", "Liquefaction zone", "share", 2, ENERGY_CALL, 1),
    ];
    // per-cell sums become per-hectare densities (cell area from the projection)
    let cell_ha = |ll: [f64; 2]| {
        let a = proj.fwd(ll);
        let b = proj.fwd([ll[0] + d.cx.scale[0], ll[1] - d.cx.scale[1]]);
        ((b[0] - a[0]) * (b[1] - a[1])).abs() / 10_000.0
    };
    for &(g, band, name, unit, digits, call, kind) in ctx_cols {
        let b = g.band(band)?;
        let v = lls
            .iter()
            .map(|&ll| {
                let x = g.at(b, ll).unwrap_or(f32::NAN);
                match kind {
                    -1 => x / cell_ha(ll) as f32,
                    -2 => 100.0 * x / (cell_ha(ll) as f32 * 10_000.0),
                    _ => x,
                }
            })
            .collect();
        col(&band.replace(":in_zone", "_zone"), name, unit, digits, call, v);
    }
    // ---- the grids the browser's flood fluid and fire run on; the hex each building stands on joins
    // their live state to the buildings (web/damage.js: damage as the water and fire spread)
    flood_grid(ctx, &d, &proj)?;
    fire_grid(ctx, &d, &proj)?;
    let hex_index = hex_grid(ctx, &d, &proj)?;
    let hex: Vec<f32> = lls
        .iter()
        .map(|ll| {
            h3o::LatLng::new(ll[1], ll[0]).ok().and_then(|p| hex_index.get(&p.to_cell(HEX_RES))).map_or(-1.0, |&k| k as f32)
        })
        .collect();
    println!("  {} of {nb} buildings stand on a hex of hex.bin", hex.iter().filter(|&&k| k >= 0.0).count());
    cols.push((json!({ "id": "hex", "name": "Hex (index into hex.bin)", "unit": "index", "digits": 0, "call": "" }), hex));
    let mut bin = Vec::with_capacity(8 + cols.len() * nb * 4);
    bin.extend_from_slice(b"HZT1");
    bin.write_u32::<LE>(nb as u32)?;
    for (_, v) in &cols {
        for &x in v {
            bin.write_f32::<LE>(x)?;
        }
    }
    std::fs::write(ctx.out.join("hazards.bin"), &bin)?;

    design_ground(ctx, &proj)?;

    // ---- infrastructure: exposure per feature, drawn on the ground
    let infra = infra(ctx, &d, &proj)?;

    let meta = json!({
        "format": "HZT1: magic, u32 count, then f32[count] per column in this order",
        "count": nb,
        "columns": cols.iter().map(|c| c.0.clone()).collect::<Vec<_>>(),
        "scenarios": SCENARIOS,
        "wildfireClasses": WUI.iter().map(|c| c.2).chain(["Burned 2017-2024"]).collect::<Vec<_>>(),
        "thresholds": { "inZone": IN_ZONE, "hot": HOT, "warm": WARM, "deep": DEEP, "mid": MID },
        "residentsPlaced": placed.round(),
        "residentsGrid": total_pop.round(),
        // check_city on today's boundary: the numbers judges re-run (residents at 100 m)
        "judged": {
            "call": CHECK_CALL,
            "population": 203777.070554924,
            "flood500": { "residents": 32484.252177045288, "built_m2": 2121423.9705707906 },
            "wildfire": { "residents": 201631.95065428104, "built_m2": 11499881.311349994 },
        },
        "infra": infra,
        // the redesign's own numbers (scripts/20_design.py) and the read_sites checks behind them
        // (its read_sites checks are listed in design_v2_checks.json once run; none are claimed before)
        "design": std::fs::read_to_string(ctx.root_cache().join("../../data/projects/design_v2.json")).ok()
            .and_then(|t| serde_json::from_str::<Value>(&t).ok())
            .map(|mut v| {
                v["checks"] = std::fs::read_to_string(ctx.root_cache().join("../../data/projects/design_v2_checks.json")).ok()
                    .and_then(|t| serde_json::from_str::<Value>(&t).ok()).unwrap_or(json!([]));
                // PangeAI's verdict on the whole design (scripts/22_judge_design.py): save_shapes + read_sites
                if let Some(j) = std::fs::read_to_string(ctx.root_cache().join("../../data/projects/design.json")).ok()
                    .and_then(|t| serde_json::from_str::<Value>(&t).ok())
                {
                    v["judged"] = json!({
                        "shapes_ref": j["shapes_ref"], "totals": j["judged_totals"], "today": j["today"],
                        "calls": j["read_sites_calls"].as_array().map(|a| a.len()).unwrap_or(0),
                    });
                }
                v
            }),
        "notHere": [
            { "hazard": "Coastal flood", "why": "inland: not modelled" },
            { "hazard": "Earthquake", "why": "475-year shaking under 0.1 g" },
            { "hazard": "Liquefaction", "why": "no shaking to trigger it" },
            { "hazard": "Landslide", "why": "no residents in a moderate-or-higher zone" },
            { "hazard": "Hot days", "why": format!("10 a year, under the 30-day rule (read_sites {HEAT_CALL})") },
        ],
    });
    std::fs::write(ctx.out.join("hazards.json"), serde_json::to_string(&meta)?)?;
    println!("  hazards.json + hazards.bin: {} columns, {:.1} MB", cols.len(), bin.len() as f64 / 1048576.0);
    Ok(())
}

/// `flood.bin`, the 50 m grid the browser's shallow-water fluid runs on:
///   magic "FLD1", u32 w, u32 h, f32 x0, z0 (city frame of cell (0, 0)'s centre), f32 dx, dz,
///   then f32[w*h] JRC depth for the 1-in-10, 1-in-100 and 1-in-500 floods (0 outside the
///   worst-case zone, so the water settles on the scored extent), then u8[w*h] source: permanent
///   water (JRC surface water in 75 % of months or more, or WorldCover water over half the cell),
///   where the water rises from. Row 0 is the northern edge; z grows southwards.
fn flood_grid(ctx: &Ctx, d: &Data, proj: &Proj) -> Result<()> {
    let g = &d.hz;
    let occ = d.cx.band("water_occurrence")?;
    let wat = d.lc.band("land_cover:water")?;
    let ll0 = [g.tie[0] + 0.5 * g.scale[0], g.tie[1] - 0.5 * g.scale[1]];
    let (a, b) = (proj.fwd(ll0), proj.fwd([ll0[0] + g.scale[0], ll0[1] - g.scale[1]]));
    let mut out = Vec::with_capacity(24 + g.w * g.h * 13);
    out.extend_from_slice(b"FLD1");
    for v in [g.w as u32, g.h as u32] {
        out.write_u32::<LE>(v)?;
    }
    for v in [a[0], a[1], b[0] - a[0], b[1] - a[1]] {
        out.write_f32::<LE>(v as f32)?;
    }
    let ll = |i: usize, j: usize| [ll0[0] + i as f64 * g.scale[0], ll0[1] - j as f64 * g.scale[1]];
    let mut wet = [0usize; 3];
    for (k, band) in [d.d10, d.d100, d.d500].into_iter().enumerate() {
        for j in 0..g.h {
            for i in 0..g.w {
                let p = ll(i, j);
                let v = if g.at0(d.z500, p) >= IN_ZONE { g.at0(band, p).clamp(0.0, 10.0) } else { 0.0 };
                wet[k] += (v > 0.0) as usize;
                out.write_f32::<LE>(v)?;
            }
        }
    }
    let mut src = 0;
    for j in 0..g.h {
        for i in 0..g.w {
            let p = ll(i, j);
            let s = d.cx.at0(occ, p) >= 75.0 || d.lc.at0(wat, p) >= 0.5;
            src += s as usize;
            out.push(s as u8);
        }
    }
    std::fs::write(ctx.out.join("flood.bin"), &out)?;
    println!("  flood.bin: {}x{} cells, wet at 1-in-10/100/500 {wet:?}, {src} source cells, {:.1} MB", g.w, g.h, out.len() as f64 / 1048576.0);
    Ok(())
}

/// `fire.bin`, the 50 m grid the browser's fire spread runs on (web/fire-sim.js reads it), on the
/// same cells as flood.bin:
///   magic "FIR1", u32 w, u32 h, f32 x0, z0, dx, dz, then f32[w*h] fuel (0..1, from the WUI map's
///   own classes), u8[w*h] zone (1 where the scored wildfire zone holds: homes the fire reaches).
fn fire_grid(ctx: &Ctx, d: &Data, proj: &Proj) -> Result<()> {
    let g = &d.hz;
    // how readily each WUI class burns: wildland most, homes among vegetation next, farmland little
    let weights: &[(&str, f32)] = &[
        ("wildfire:non-WUI wildland, forest/shrubland/wetland", 1.0),
        ("wildfire:non-WUI wildland, grassland", 0.6),
        ("wildfire:WUI intermix, forest/shrubland/wetland", 0.8),
        ("wildfire:WUI interface, forest/shrubland/wetland", 0.5),
        ("wildfire:WUI intermix, grassland", 0.6),
        ("wildfire:WUI interface, grassland", 0.4),
        ("wildfire:non-WUI other land cover", 0.12),
    ];
    let bands: Vec<(usize, f32)> = weights.iter().map(|&(n, w)| Ok((g.band(n)?, w))).collect::<Result<_>>()?;
    let ll0 = [g.tie[0] + 0.5 * g.scale[0], g.tie[1] - 0.5 * g.scale[1]];
    let (a, b) = (proj.fwd(ll0), proj.fwd([ll0[0] + g.scale[0], ll0[1] - g.scale[1]]));
    let mut out = Vec::with_capacity(28 + g.w * g.h * 5);
    out.extend_from_slice(b"FIR1");
    for v in [g.w as u32, g.h as u32] {
        out.write_u32::<LE>(v)?;
    }
    for v in [a[0], a[1], b[0] - a[0], b[1] - a[1]] {
        out.write_f32::<LE>(v as f32)?;
    }
    let ll = |i: usize, j: usize| [ll0[0] + i as f64 * g.scale[0], ll0[1] - j as f64 * g.scale[1]];
    let mut fuelled = 0;
    for j in 0..g.h {
        for i in 0..g.w {
            let p = ll(i, j);
            let f: f32 = bands.iter().map(|&(k, w)| g.at0(k, p) * w).sum::<f32>().clamp(0.0, 1.0);
            fuelled += (f > 0.05) as usize;
            out.write_f32::<LE>(f)?;
        }
    }
    let mut zone = 0;
    for j in 0..g.h {
        for i in 0..g.w {
            let z = g.at0(d.wzone, ll(i, j)) >= IN_ZONE;
            zone += z as usize;
            out.push(z as u8);
        }
    }
    std::fs::write(ctx.out.join("fire.bin"), &out)?;
    println!("  fire.bin: {}x{} cells, {fuelled} with fuel, {zone} in the wildfire zone, {:.1} MB", g.w, g.h, out.len() as f64 / 1048576.0);
    Ok(())
}

/// H3 resolution of the hexagons the browser's water and fire run on (PangeAI works in H3 hexes):
/// 10 is ~15,000 m² a hex, 66 m an edge, about the hazard data's own 90 m grain.
const HEX_RES: h3o::Resolution = h3o::Resolution::Ten;

/// `hex.bin`: the H3 hexes covering the export, with what the water and fire need, averaged from the
/// 50 m cells whose centres fall in each hex (web/hex-grid.js reads it):
///   magic "HEX1", u32 n, then column by column: u64[n] H3 index, f32[n] x, f32[n] z (centre, city
///   frame), f32[n*12] boundary (6 corners x, z), i32[n*6] neighbours (-1 none), f32[n] area m²,
///   f32[n] x3 JRC depth 1-in-10/100/500 (0 outside the worst-case zone), f32[n] fire fuel,
///   u8[n] river/lake source, u8[n] in the wildfire zone, u8[n] a redesign quarter (built up in the
///   redesign: no fuel). A hex counts as in a zone, or a quarter, when half its cells are.
/// Returns each hex's index in hex.bin.
fn hex_grid(ctx: &Ctx, d: &Data, proj: &Proj) -> Result<HashMap<h3o::CellIndex, i32>> {
    use h3o::{CellIndex, LatLng};
    let g = &d.hz;
    let occ = d.cx.band("water_occurrence")?;
    let wat = d.lc.band("land_cover:water")?;
    let fuel_w: Vec<(usize, f32)> = [
        ("wildfire:non-WUI wildland, forest/shrubland/wetland", 1.0),
        ("wildfire:non-WUI wildland, grassland", 0.6),
        ("wildfire:WUI intermix, forest/shrubland/wetland", 0.8),
        ("wildfire:WUI interface, forest/shrubland/wetland", 0.5),
        ("wildfire:WUI intermix, grassland", 0.6),
        ("wildfire:WUI interface, grassland", 0.4),
        ("wildfire:non-WUI other land cover", 0.12),
    ]
    .iter()
    .map(|&(n, w)| Ok((g.band(n)?, w)))
    .collect::<Result<_>>()?;
    // sums per hex over the 50 m cells inside the exported area
    #[derive(Default, Clone)]
    struct Acc { n: f32, d: [f32; 3], z500: f32, src: f32, fuel: f32, wz: f32, quarter: f32 }
    let design = crate::design::Cells::load(&ctx.root_cache().join(crate::design::CELLS)).ok();
    let mut acc: HashMap<CellIndex, Acc> = HashMap::new();
    for j in 0..g.h {
        for i in 0..g.w {
            let ll = [g.tie[0] + (i as f64 + 0.5) * g.scale[0], g.tie[1] - (j as f64 + 0.5) * g.scale[1]];
            let Some(k) = g.cell(ll) else { continue };
            if !g.px[k * g.spp + d.z500].is_finite() {
                continue; // outside the exported area
            }
            let cell = LatLng::new(ll[1], ll[0])?.to_cell(HEX_RES);
            let a = acc.entry(cell).or_default();
            let zone = g.at0(d.z500, ll) >= IN_ZONE;
            a.n += 1.0;
            for (m, band) in [d.d10, d.d100, d.d500].into_iter().enumerate() {
                if zone {
                    a.d[m] += g.at0(band, ll).clamp(0.0, 10.0);
                }
            }
            a.z500 += zone as u8 as f32;
            a.src += (d.cx.at0(occ, ll) >= 75.0 || d.lc.at0(wat, ll) >= 0.5) as u8 as f32;
            a.fuel += fuel_w.iter().map(|&(b, w)| g.at0(b, ll) * w).sum::<f32>().clamp(0.0, 1.0);
            a.wz += (g.at0(d.wzone, ll) >= IN_ZONE) as u8 as f32;
            a.quarter += design.as_ref().is_some_and(|c| c.at(ll) == 3) as u8 as f32;
        }
    }
    let mut cells: Vec<CellIndex> = acc.keys().copied().collect();
    cells.sort_unstable();
    let index: HashMap<CellIndex, i32> = cells.iter().enumerate().map(|(k, &c)| (c, k as i32)).collect();
    let n = cells.len();
    let mut out = Vec::with_capacity(8 + n * 120);
    out.extend_from_slice(b"HEX1");
    out.write_u32::<LE>(n as u32)?;
    for c in &cells {
        out.write_u64::<LE>(u64::from(*c))?;
    }
    let centres: Vec<[f64; 2]> = cells.iter().map(|&c| { let ll = LatLng::from(c); proj.fwd([ll.lng(), ll.lat()]) }).collect();
    for k in 0..2 {
        for c in &centres {
            out.write_f32::<LE>(c[k] as f32)?;
        }
    }
    let mut areas = Vec::with_capacity(n);
    for c in &cells {
        let b: Vec<[f64; 2]> = c.boundary().iter().map(|ll| proj.fwd([ll.lng(), ll.lat()])).collect();
        let mut pts = [[0.0f64; 2]; 6];
        for (m, p) in b.iter().take(6).enumerate() {
            pts[m] = *p;
        }
        areas.push((0..6).map(|m| pts[m][0] * pts[(m + 1) % 6][1] - pts[(m + 1) % 6][0] * pts[m][1]).sum::<f64>().abs() / 2.0);
        for p in pts {
            out.write_f32::<LE>(p[0] as f32)?;
            out.write_f32::<LE>(p[1] as f32)?;
        }
    }
    for c in &cells {
        let ring: Vec<CellIndex> = c.grid_disk::<Vec<_>>(1).into_iter().filter(|x| x != c).collect();
        for m in 0..6 {
            out.write_i32::<LE>(ring.get(m).and_then(|x| index.get(x)).copied().unwrap_or(-1))?;
        }
    }
    for a in &areas {
        out.write_f32::<LE>(*a as f32)?;
    }
    let (mut wet, mut src_n, mut zone_n) = ([0usize; 3], 0usize, 0usize);
    let accs: Vec<&Acc> = cells.iter().map(|c| &acc[c]).collect();
    for m in 0..3 {
        for a in &accs {
            // the hex floods where half its cells are in the zone; its depth is their mean
            let in_zone = a.z500 >= a.n * 0.5;
            let v = if in_zone { a.d[m] / a.z500.max(1.0) } else { 0.0 };
            wet[m] += (v > 0.0) as usize;
            out.write_f32::<LE>(v)?;
        }
    }
    for a in &accs {
        out.write_f32::<LE>(a.fuel / a.n)?;
    }
    for a in &accs {
        let s = a.src >= a.n * 0.5;
        src_n += s as usize;
        out.push(s as u8);
    }
    for a in &accs {
        let z = a.wz >= a.n * 0.5;
        zone_n += z as usize;
        out.push(z as u8);
    }
    let mut quarter_n = 0;
    for a in &accs {
        let q = a.quarter >= a.n * 0.5;
        quarter_n += q as usize;
        out.push(q as u8);
    }
    println!("  hex.bin: {quarter_n} hexes are redesign quarters");
    std::fs::write(ctx.out.join("hex.bin"), &out)?;
    println!("  hex.bin: {n} H3 res-10 hexes, wet at 1-in-10/100/500 {wet:?}, {src_n} river/lake, {zone_n} in the wildfire zone, {:.1} MB", out.len() as f64 / 1048576.0);
    Ok(index)
}

/// The redesign's vacated land given back (data/projects/design_v2_green.geojson, from
/// scripts/20_design.py), as ground meshes the browser shows in Redesign: infra_design_wetland.bin
/// (the flood plain) and infra_design_forest.bin (the forest plots).
fn design_ground(ctx: &Ctx, proj: &Proj) -> Result<()> {
    let path = ctx.root_cache().join("../../data/projects/design_v2_green.geojson");
    let Ok(text) = std::fs::read_to_string(&path) else {
        println!("  no {}: no redesign ground", path.display());
        return Ok(());
    };
    let gj: Value = serde_json::from_str(&text)?;
    let coords = |c: &Value| -> Vec<[f64; 2]> { c.as_array().into_iter().flatten().filter_map(|q| Some(proj.fwd([q[0].as_f64()?, q[1].as_f64()?]))).collect() };
    for f in gj["features"].as_array().into_iter().flatten() {
        let kind = f["properties"]["kind"].as_str().unwrap_or("green");
        let g = &f["geometry"];
        let polys: Vec<&Value> = if g["type"] == "Polygon" { vec![&g["coordinates"]] } else { g["coordinates"].as_array().into_iter().flatten().collect() };
        let mut tris = Tris::default();
        for poly in polys {
            tris.polygon(&poly.as_array().into_iter().flatten().map(coords).collect::<Vec<_>>());
        }
        std::fs::write(ctx.out.join(format!("infra_design_{kind}.bin")), tris.to_sfl1()?)?;
        println!("  design ground {kind}: {} triangles", tris.idx.len() / 3);
    }
    Ok(())
}

/// Infrastructure features: exposure to each scenario, and a ground mesh per kind.
fn infra(ctx: &Ctx, d: &Data, proj: &Proj) -> Result<Value> {
    let dir = ctx.root_cache().join(FEATURES);
    let mut out = serde_json::Map::new();
    for &(kind, call) in FEATURE_CALLS {
        let gj: Value = serde_json::from_str(&std::fs::read_to_string(dir.join(format!("{kind}.geojson")))?)?;
        let mut feats = Vec::new();
        let mut tris = Tris::default();
        let coords = |c: &Value| -> Vec<[f64; 2]> { c.as_array().into_iter().flatten().filter_map(|q| Some([q[0].as_f64()?, q[1].as_f64()?])).collect() };
        for f in gj["features"].as_array().into_iter().flatten() {
            let g = &f["geometry"];
            let p = &f["properties"];
            let name = p["name"].as_str().unwrap_or("").to_string();
            match g["type"].as_str() {
                Some("Point") => {
                    let ll = [g["coordinates"][0].as_f64().unwrap_or(0.0), g["coordinates"][1].as_f64().unwrap_or(0.0)];
                    tris.disc(proj.fwd(ll), if kind == "power_plants" { 60.0 } else { 9.0 });
                    feats.push(json!({ "name": name, "props": p, "hits": hits(d, ll) }));
                }
                Some("LineString") | Some("MultiLineString") => {
                    let lines: Vec<Vec<[f64; 2]>> = if g["type"] == "LineString" {
                        vec![coords(&g["coordinates"])]
                    } else {
                        g["coordinates"].as_array().into_iter().flatten().map(coords).collect()
                    };
                    let half = match kind {
                        "railways" => 3.0,
                        "power_lines" => 2.5,
                        _ => 5.0,
                    };
                    let (mut len, mut zl) = (0.0, [0.0f64; 5]);
                    for l in &lines {
                        tris.line(&l.iter().map(|&ll| proj.fwd(ll)).collect::<Vec<_>>(), half);
                        // exposure sampled every 10 m along the line
                        for w in l.windows(2) {
                            let (a, b) = (proj.fwd(w[0]), proj.fwd(w[1]));
                            let seg = ((b[0] - a[0]).powi(2) + (b[1] - a[1]).powi(2)).sqrt();
                            let n = (seg / 10.0).ceil().max(1.0) as usize;
                            for i in 0..n {
                                let t = (i as f64 + 0.5) / n as f64;
                                let ll = [w[0][0] + (w[1][0] - w[0][0]) * t, w[0][1] + (w[1][1] - w[0][1]) * t];
                                for (k, on) in hits(d, ll).into_iter().enumerate() {
                                    if on {
                                        zl[k] += seg / n as f64;
                                    }
                                }
                            }
                            len += seg;
                        }
                    }
                    feats.push(json!({ "name": name, "props": p, "length_m": len.round(), "hits_m": zl.map(|v| v.round()) }));
                }
                Some("Polygon") | Some("MultiPolygon") => {
                    let polys: Vec<&Value> = if g["type"] == "Polygon" { vec![&g["coordinates"]] } else { g["coordinates"].as_array().into_iter().flatten().collect() };
                    for poly in polys {
                        let rings: Vec<Vec<[f64; 2]>> = poly.as_array().into_iter().flatten().map(|r| coords(r).iter().map(|&ll| proj.fwd(ll)).collect()).collect();
                        tris.polygon(&rings);
                    }
                    feats.push(json!({ "name": name, "props": p }));
                }
                _ => {}
            }
        }
        std::fs::write(ctx.out.join(format!("infra_{kind}.bin")), tris.to_sfl1()?)?;
        println!("  infra {kind}: {} features, {} triangles", feats.len(), tris.idx.len() / 3);
        out.insert(kind.to_string(), json!({ "call": call, "features": feats }));
    }
    Ok(Value::Object(out))
}

/// Ground triangles in the city frame (x, z), in ground.rs's land / water / parks format.
#[derive(Default)]
pub(crate) struct Tris {
    pub(crate) pos: Vec<[f32; 2]>,
    pub(crate) idx: Vec<u32>,
}

impl Tris {
    fn disc(&mut self, c: [f64; 2], r: f64) {
        const N: u32 = 12;
        let base = self.pos.len() as u32;
        self.pos.push([c[0] as f32, c[1] as f32]);
        for i in 0..N {
            let a = i as f64 / N as f64 * std::f64::consts::TAU;
            self.pos.push([(c[0] + r * a.cos()) as f32, (c[1] + r * a.sin()) as f32]);
        }
        for i in 0..N {
            self.idx.extend([base, base + 1 + i, base + 1 + (i + 1) % N]);
        }
    }
    fn line(&mut self, xz: &[[f64; 2]], half: f64) {
        for w in xz.windows(2) {
            let (a, b) = (w[0], w[1]);
            let (dx, dz) = (b[0] - a[0], b[1] - a[1]);
            let l = (dx * dx + dz * dz).sqrt();
            if l < 0.01 {
                continue;
            }
            let (nx, nz) = (-dz / l * half, dx / l * half);
            let base = self.pos.len() as u32;
            for p in [[a[0] + nx, a[1] + nz], [a[0] - nx, a[1] - nz], [b[0] - nx, b[1] - nz], [b[0] + nx, b[1] + nz]] {
                self.pos.push([p[0] as f32, p[1] as f32]);
            }
            self.idx.extend([base, base + 1, base + 2, base, base + 2, base + 3]);
        }
    }
    fn polygon(&mut self, rings: &[Vec<[f64; 2]>]) {
        let mut flat = Vec::new();
        let mut holes = Vec::new();
        for r in rings {
            let r = if r.len() > 1 && r.first() == r.last() { &r[..r.len() - 1] } else { &r[..] };
            if r.len() < 3 {
                continue;
            }
            if !flat.is_empty() {
                holes.push(flat.len() / 2);
            }
            flat.extend(r.iter().flat_map(|p| [p[0], p[1]]));
        }
        let Ok(idx) = earcutr::earcut(&flat, &holes, 2) else { return };
        let base = self.pos.len() as u32;
        self.pos.extend(flat.chunks_exact(2).map(|c| [c[0] as f32, c[1] as f32]));
        self.idx.extend(idx.into_iter().map(|i| base + i as u32));
    }
    pub(crate) fn to_sfl1(&self) -> Result<Vec<u8>> {
        let mut b = Vec::with_capacity(12 + self.pos.len() * 8 + self.idx.len() * 4);
        b.extend_from_slice(crate::ground::LAYER_MAGIC);
        b.write_u32::<LE>(self.pos.len() as u32)?;
        b.write_u32::<LE>(self.idx.len() as u32)?;
        for p in &self.pos {
            b.write_f32::<LE>(p[0])?;
            b.write_f32::<LE>(p[1])?;
        }
        for &i in &self.idx {
            b.write_u32::<LE>(i)?;
        }
        Ok(b)
    }
}

/// Footprint area (m²) of a building's parts: outer rings minus holes.
fn footprint_m2(parts: &[Vec<Vec<[f64; 2]>>]) -> f64 {
    let a = |r: &[[f64; 2]]| (0..r.len()).map(|i| r[i][0] * r[(i + 1) % r.len()][1] - r[(i + 1) % r.len()][0] * r[i][1]).sum::<f64>().abs() / 2.0;
    parts.iter().map(|p| p.iter().enumerate().map(|(k, r)| if k == 0 { a(r) } else { -a(r) }).sum::<f64>()).sum::<f64>().max(0.0)
}

/// One item per category, listing its buildings.
fn group_items(groups: &HashMap<&str, Vec<u32>>, cats: &[Category], what: &str, note: &str) -> Vec<Item> {
    cats.iter()
        .filter_map(|c| {
            let m = groups.get(c.id.as_str()).filter(|m| !m.is_empty())?;
            Some(Item {
                name: format!("{what}: {}", c.name.to_lowercase()),
                category: c.id.clone(),
                role: "other".into(),
                loc: json!({ "gids": m }),
                note: Some(note.to_string()),
                source: "pangeai".into(),
                ..Default::default()
            })
        })
        .collect()
}

fn layer(id: &str, name: &str, description: &str, licence: &str, categories: Vec<Category>, items: Vec<Item>) -> Layer {
    Layer { id: id.into(), name: name.into(), description: description.into(), licence: licence.into(), publishable: true, generated: true, categories, items }
}

fn write(dir: &Path, l: Layer) -> Result<()> {
    let p: PathBuf = dir.join(format!("{}.json", l.id));
    if !crate::layers::writable(&p) {
        println!("  {} is user-maintained: not regenerated", p.display());
        return Ok(());
    }
    let n: usize = l.items.iter().map(|it| it.loc["gids"].as_array().map_or(1, Vec::len)).sum();
    std::fs::write(&p, serde_json::to_string(&l)?)?;
    println!("  layer {}: {n} buildings", l.id);
    Ok(())
}
