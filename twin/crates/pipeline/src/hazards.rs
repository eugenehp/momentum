//! Hazard layers from a PangeAI `export_grid` GeoTIFF (EPSG:4326, one band
//! per layer, band names in the GDAL metadata). Each building is read at its
//! footprint centroid and written into generated occupancy layers
//! (`layers/<city>/flood.json`, `wildfire.json`), which `resolve` turns into
//! colours, legend switches and card entries like any other layer.
//!
//! Zone rules follow PangeAI `list_layers` (call a453cb4bd9b84973):
//!   flood_river: depth > 0 and not permanent water (the `flood_river:in_zone` band)
//!   wildfire:    WUI class 1-4, or burned 2017-2024 (the `wildfire:in_zone` band)
//! A building counts as in a zone when at least half of its 50 m cell is.

use crate::city::Ctx;
use crate::layers::{cat, load_buildings, Item, Layer};
use anyhow::{bail, Context, Result};
use serde_json::json;
use std::collections::HashMap;
use std::path::{Path, PathBuf};

/// The export, kept with the hackathon data (outside the twin's workspace).
const GRID: &str = "../../data/raw/grids/hazards_50m.tif";
/// PangeAI receipts for the export above.
const EXPORT_CALL: &str = "3006536abf963ada";
const RULES_CALL: &str = "a453cb4bd9b84973";
/// Share of a cell in the zone for a building in it to count.
const IN_ZONE: f32 = 0.5;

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
    /// Value of band `b` at lon/lat; None outside the grid or nodata.
    fn at(&self, b: usize, ll: [f64; 2]) -> Option<f32> {
        let (i, j) = ((ll[0] - self.tie[0]) / self.scale[0], (self.tie[1] - ll[1]) / self.scale[1]);
        if i < 0.0 || j < 0.0 || i as usize >= self.w || j as usize >= self.h {
            return None;
        }
        let v = self.px[(j as usize * self.w + i as usize) * self.spp + b];
        v.is_finite().then_some(v)
    }
}

pub fn generate(ctx: &Ctx, dir: &Path) -> Result<()> {
    let path: PathBuf = ctx.root_cache().join(GRID);
    let g = Grid::load(&path).with_context(|| format!("read {}", path.display()))?;
    println!("hazards: {}x{} cells, {} bands from {}", g.w, g.h, g.spp, path.display());
    let (bs, _) = load_buildings(ctx)?;
    let proj = crate::geom::Proj::new(ctx.city.origin);
    let lls: Vec<[f64; 2]> = bs.iter().map(|b| proj.inv(b.c)).collect();

    // River flood: one item per building, so its card shows its own depths.
    let (d500, z500, d100, d10) =
        (g.band("flood_river")?, g.band("flood_river:in_zone")?, g.band("flood_river_rp100")?, g.band("flood_river_rp10")?);
    let mut flood = Vec::new();
    let mut nf = [0usize; 3];
    for (gid, &ll) in lls.iter().enumerate() {
        if g.at(z500, ll).unwrap_or(0.0) < IN_ZONE {
            continue;
        }
        let (a, b, c) = (g.at(d500, ll).unwrap_or(0.0), g.at(d100, ll).unwrap_or(0.0), g.at(d10, ll).unwrap_or(0.0));
        // By worst-case depth: what a design has to answer (raise, lift a floor, move).
        // Not by frequency: a 50 m cell on a lake shore carries lake water in its 1-in-10 mean.
        let (k, cat) = if a >= 2.0 { (0, "deep") } else if a >= 0.5 { (1, "mid") } else { (2, "shallow") };
        nf[k] += 1;
        flood.push(Item {
            name: format!("Worst-case river flood: {a:.1} m deep"),
            category: cat.into(),
            role: "other".into(),
            loc: json!({ "gid": gid }),
            note: Some(format!(
                "Mean depth in its 50 m cell: 1-in-500 years {a:.2} m, 1-in-100 years {b:.2} m, 1-in-10 years {c:.2} m. \
                 JRC GloFAS v2.1 via PangeAI export_grid {EXPORT_CALL}."
            )),
            source: "pangeai".into(),
            ..Default::default()
        });
    }
    write(
        dir,
        Layer {
            id: "flood".into(),
            name: "River flood".into(),
            description: format!(
                "Buildings in the 1-in-500-year river flood zone (the worst case), by its depth there. \
                 Zone rule from PangeAI list_layers {RULES_CALL}; depths from export_grid {EXPORT_CALL}."
            ),
            licence: "JRC global river flood hazard v2.1 (CC BY 4.0) via PangeAI".into(),
            publishable: true,
            generated: true,
            categories: vec![
                cat("deep", "Over 2 m: upper floors", "#0b3d91", None),
                cat("mid", "0.5-2 m: ground floor", "#2f7fd1", None),
                cat("shallow", "Under 0.5 m: at the door", "#8cc4f0", None),
            ],
            items: flood,
        },
    )?;
    println!("  flood: {} buildings (over 2 m {}, 0.5-2 m {}, under 0.5 m {})", nf.iter().sum::<usize>(), nf[0], nf[1], nf[2]);

    // Wildfire: one item per class, listing its buildings.
    let zone = g.band("wildfire:in_zone")?;
    let classes: Vec<usize> = WUI.iter().map(|c| g.band(c.1)).collect::<Result<_>>()?;
    let mut members: Vec<Vec<u32>> = vec![Vec::new(); WUI.len() + 1];
    for (gid, &ll) in lls.iter().enumerate() {
        if g.at(zone, ll).unwrap_or(0.0) < IN_ZONE {
            continue;
        }
        let shares: Vec<f32> = classes.iter().map(|&b| g.at(b, ll).unwrap_or(0.0)).collect();
        let (k, best) = shares.iter().enumerate().fold((WUI.len(), 0.0f32), |a, (k, &s)| if s > a.1 { (k, s) } else { a });
        members[if best > 0.0 { k } else { WUI.len() }].push(gid as u32);
    }
    let mut cats: Vec<_> = WUI.iter().map(|c| cat(c.0, c.2, c.3, None)).collect();
    cats.push(cat("burned", "Burned 2017-2024", "#4a1010", None));
    let names: Vec<&str> = WUI.iter().map(|c| c.2).chain(["Burned 2017-2024"]).collect();
    let items = members
        .iter()
        .zip(&cats)
        .zip(&names)
        .filter(|((m, _), _)| !m.is_empty())
        .map(|((m, c), name)| Item {
            name: format!("Wildfire zone: {}", name.to_lowercase()),
            category: c.id.clone(),
            role: "other".into(),
            loc: json!({ "gids": m }),
            note: Some(format!(
                "The most common wildland-urban interface class in its 50 m cell. Global WUI 2020 and NASA MODIS burns 2017-2024 \
                 via PangeAI export_grid {EXPORT_CALL}."
            )),
            source: "pangeai".into(),
            ..Default::default()
        })
        .collect();
    write(
        dir,
        Layer {
            id: "wildfire".into(),
            name: "Wildfire".into(),
            description: format!(
                "Buildings where homes meet wildland (Global WUI 2020) or land burned in 2017-2024. \
                 Zone rule from PangeAI list_layers {RULES_CALL}; classes from export_grid {EXPORT_CALL}."
            ),
            licence: "Global WUI 2020 (Schug et al., CC BY 4.0); NASA MODIS MCD64A1 (CC0); via PangeAI".into(),
            publishable: true,
            generated: true,
            categories: cats,
            items,
        },
    )?;
    let nw: Vec<usize> = members.iter().map(Vec::len).collect();
    println!("  wildfire: {} buildings {nw:?}", nw.iter().sum::<usize>());
    Ok(())
}

fn write(dir: &Path, l: Layer) -> Result<()> {
    let p = dir.join(format!("{}.json", l.id));
    if !crate::layers::writable(&p) {
        println!("  {} is user-maintained: not regenerated", p.display());
        return Ok(());
    }
    std::fs::write(&p, serde_json::to_string(&l)?)?;
    Ok(())
}
