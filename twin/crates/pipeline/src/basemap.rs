//! Basemap for the Map / Satellite / Hybrid switch: aerial imagery cut to the terrain tiles, and
//! the street network as ground ribbons. Writes web/data/<city>/{basemap.json,
//! imagery/<level>/t_<ti>_<tj>.jpg, roads_<class>.bin}. Needs `ground` first (terrain.json).
//! Cities without an entry in BASEMAPS are skipped. See FORMAT.md "Basemap".

use crate::city::Ctx;
use crate::geom::Proj;
use crate::hazards::Tris;
use geo::{Coord, LineString, Simplify};
use anyhow::{bail, Context, Result};
use serde_json::{json, Value};
use std::io::Read;
use std::time::Duration;

struct Basemap {
    city: &'static str,
    /// WMS GetMap endpoint and layer; requested in EPSG:4326 (lat, lon axis order, WMS 1.3.0)
    wms: &'static str,
    layer: &'static str,
    imagery_name: &'static str,
    imagery_attribution: &'static str,
}

const BASEMAPS: &[Basemap] = &[Basemap {
    city: "potsdam",
    wms: "https://isk.geobasis-bb.de/mapproxy/dop20c/service/wms",
    layer: "bebb_dop20c",
    imagery_name: "Digitale Orthophotos DOP20c Brandenburg / Berlin",
    imagery_attribution: "© GeoBasis-DE/LGB, dl-de/by-2-0; © Geoportal Berlin, dl-de/by-2-0 (Daten geändert)",
}];

/// Imagery levels: the longest tile side in pixels. A terrain tile is 256 cells (2.6 km at 10 m),
/// so `lo` is ~10 m a pixel (the whole city in ~1.5 MB, loaded first) and `hi` ~2.5 m.
const LEVELS: &[(&str, u32, u8)] = &[("lo", 256, 70), ("hi", 1024, 78)];

/// Street centrelines are simplified to this tolerance (m) before they are meshed.
const SIMPLIFY_M: f64 = 1.0;

const OVERPASS: &str = "https://overpass-api.de/api/interpreter";
const USER_AGENT: &str = "momentum-twin pipeline (TUM.ai hackathon)";

/// Road classes: file, OSM highway values, ribbon half-width (m).
pub const ROADS: &[(&str, &[&str], f64)] = &[
    ("major", &["motorway", "trunk", "primary", "secondary", "motorway_link", "trunk_link", "primary_link", "secondary_link"], 6.0),
    ("minor", &["tertiary", "tertiary_link", "unclassified", "residential", "living_street", "pedestrian", "service"], 3.2),
    ("paths", &["footway", "cycleway", "path", "track", "steps", "bridleway"], 1.1),
];

/// Whether the city has a basemap (imagery and OSM streets).
pub fn has_basemap(city: &str) -> bool {
    BASEMAPS.iter().any(|b| b.city == city)
}

pub fn run(ctx: &Ctx) -> Result<()> {
    let Some(bm) = BASEMAPS.iter().find(|b| b.city == ctx.city.id) else {
        println!("no basemap for {}: skipped", ctx.city.id);
        return Ok(());
    };
    let terrain: Value = serde_json::from_str(&std::fs::read_to_string(ctx.out.join("terrain.json")).context("run ground first")?)?;
    let proj = Proj::new(ctx.city.origin);
    let imagery = imagery(ctx, bm, &terrain, &proj)?;
    let roads = roads(ctx, &proj)?;
    let meta = json!({
        "imagery": imagery,
        "roads": roads,
        "attribution": format!("Imagery: {}. Streets: OpenStreetMap contributors (ODbL).", bm.imagery_attribution),
    });
    std::fs::write(ctx.out.join("basemap.json"), serde_json::to_string(&meta)?)?;
    Ok(())
}

fn agent() -> ureq::Agent {
    ureq::AgentBuilder::new()
        .timeout_connect(Duration::from_secs(30))
        .timeout_read(Duration::from_secs(300))
        .user_agent(USER_AGENT)
        .build()
}

/// One JPEG per terrain tile and level, covering the tile's vertices exactly: pixel row 0 is the
/// tile's northern edge (z = z0 + j0·cell), column 0 its western edge, so a vertex at (lx, lz) in
/// the tile takes uv = (lx / width, lz / height).
fn imagery(ctx: &Ctx, bm: &Basemap, terrain: &Value, proj: &Proj) -> Result<Value> {
    let f = |k: &str| terrain[k].as_f64().with_context(|| format!("terrain.json: {k}"));
    let (x0, z0, cell) = (f("x0")?, f("z0")?, f("cell")?);
    let tiles = terrain["tiles"].as_array().context("terrain.json: tiles")?;
    let a = agent();
    let mut out = Vec::new();
    for t in tiles {
        let g = |k: &str| t[k].as_f64().unwrap_or(0.0);
        let (bx0, bz0) = (x0 + g("i0") * cell, z0 + g("j0") * cell);
        let (w, h) = ((g("nx") - 1.0) * cell, (g("nz") - 1.0) * cell);
        let [west, north] = proj.inv([bx0, bz0]);
        let [east, south] = proj.inv([bx0 + w, bz0 + h]);
        let stem = t["file"].as_str().context("tile file")?.trim_start_matches("terrain/").trim_end_matches(".bin");
        let mut files = serde_json::Map::new();
        // the ring beyond the city (City::ground_margin_m) gets the coarse level only: the browser
        // asks the WMS for finer images near the camera anyway
        let [cw, cs, ce, cn] = ctx.city.bbox;
        let in_city = west < ce && east > cw && south < cn && north > cs;
        for &(level, size, quality) in &LEVELS[..if in_city { LEVELS.len() } else { 1 }] {
            let s = size as f64 / w.max(h);
            let (pw, ph) = ((w * s).round().max(1.0) as u32, (h * s).round().max(1.0) as u32);
            let rel = format!("imagery/{level}/{stem}.jpg");
            let path = ctx.out.join(&rel);
            if !path.exists() {
                std::fs::create_dir_all(path.parent().unwrap())?;
                let url = format!(
                    "{}?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS={}&STYLES=&CRS=EPSG:4326&BBOX={south},{west},{north},{east}&WIDTH={pw}&HEIGHT={ph}&FORMAT=image/jpeg&QUALITY={quality}",
                    bm.wms, bm.layer
                );
                let body = get_bytes(&a, &url)?;
                if !body.starts_with(&[0xff, 0xd8]) {
                    bail!("{rel}: not a JPEG ({})", String::from_utf8_lossy(&body[..body.len().min(300)]));
                }
                std::fs::write(&path, &body)?;
            }
            files.insert(level.into(), json!({ "file": rel, "w": pw, "h": ph }));
        }
        out.push(Value::Object(files));
    }
    let bytes = |level: &str| -> u64 { out.iter().filter_map(|t| std::fs::metadata(ctx.out.join(t[level]["file"].as_str()?)).ok()).map(|m| m.len()).sum() };
    for &(level, size, _) in LEVELS {
        let n = out.iter().filter(|t| t.get(level).is_some()).count();
        println!("  imagery {level}: {n} tiles, {size} px, {:.1} MB", bytes(level) as f64 / 1e6);
    }
    // a level a tile no longer has (the ring's fine images from a build without it): removed
    let keep: std::collections::HashSet<String> = out.iter().flat_map(|t| t.as_object().unwrap().values().filter_map(|f| f["file"].as_str().map(String::from))).collect();
    for &(level, _, _) in LEVELS {
        for e in std::fs::read_dir(ctx.out.join("imagery").join(level))? {
            let p = e?.path();
            let rel = format!("imagery/{level}/{}", p.file_name().unwrap().to_string_lossy());
            if rel.ends_with(".jpg") && !keep.contains(&rel) {
                std::fs::remove_file(&p)?;
            }
        }
    }
    // the browser asks the WMS itself for finer images near the camera (it sends CORS headers):
    // the city frame's lon/lat per metre for its bboxes (geom.rs Proj is linear)
    let ([lon0, lat0], [lon1, lat1]) = (proj.inv([0.0, 0.0]), proj.inv([1000.0, 1000.0]));
    Ok(json!({
        "source": bm.imagery_name, "attribution": bm.imagery_attribution,
        "levels": LEVELS.iter().map(|l| l.0).collect::<Vec<_>>(), "tiles": out,
        "wms": { "url": bm.wms, "layer": bm.layer, "lon0": lon0, "lat0": lat0, "lonPerM": (lon1 - lon0) / 1000.0, "latPerM": (lat0 - lat1) / 1000.0 },
    }))
}

/// OSM streets in the city bbox (Overpass, cached in cache/<city>/osm_roads.json, with tags and
/// geometry). Shared with `streets` (the canal candidates).
pub fn osm_roads(ctx: &Ctx) -> Result<Value> {
    let cache = ctx.cache.join("osm_roads.json");
    if !cache.exists() {
        let [w, s, e, n] = ctx.city.bbox;
        let all: Vec<&str> = ROADS.iter().flat_map(|r| r.1.iter().copied()).collect();
        let q = format!("[out:json][timeout:300];way[\"highway\"~\"^({})$\"]({s},{w},{n},{e});out tags geom;", all.join("|"));
        println!("  overpass: streets in the bbox (a minute or two)...");
        let r = agent().post(OVERPASS).send_form(&[("data", &q)]).context("overpass")?;
        let mut body = Vec::new();
        r.into_reader().read_to_end(&mut body)?;
        let tmp = cache.with_extension("tmp");
        std::fs::write(&tmp, &body)?;
        std::fs::rename(&tmp, &cache)?;
    }
    Ok(serde_json::from_str(&std::fs::read_to_string(&cache)?)?)
}

/// OSM streets in the city bbox, as one ribbon mesh per class.
fn roads(ctx: &Ctx, proj: &Proj) -> Result<Value> {
    let osm = osm_roads(ctx)?;
    let mut tris: Vec<Tris> = ROADS.iter().map(|_| Tris::default()).collect();
    let mut km = vec![0.0f64; ROADS.len()];
    for el in osm["elements"].as_array().into_iter().flatten() {
        let tags = &el["tags"];
        let Some(hw) = tags["highway"].as_str() else { continue };
        // tunnels are underground; areas (pedestrian squares) are not lines
        if tags["tunnel"].as_str().is_some_and(|t| t != "no") || tags["area"] == "yes" {
            continue;
        }
        let Some(c) = ROADS.iter().position(|r| r.1.contains(&hw)) else { continue };
        let pts: Vec<[f64; 2]> = el["geometry"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(|p| Some(proj.fwd([p["lon"].as_f64()?, p["lat"].as_f64()?])))
            .collect();
        if pts.len() < 2 {
            continue;
        }
        let half = ROADS[c].2 * if hw == "service" { 0.7 } else { 1.0 };
        let line: LineString<f64> = pts.iter().map(|p| Coord { x: p[0], y: p[1] }).collect();
        let pts: Vec<[f64; 2]> = line.simplify(SIMPLIFY_M).0.iter().map(|c| [c.x, c.y]).collect();
        strip(&mut tris[c], &pts, half);
        km[c] += pts.windows(2).map(|w| ((w[1][0] - w[0][0]).powi(2) + (w[1][1] - w[0][1]).powi(2)).sqrt()).sum::<f64>() / 1000.0;
    }
    let mut out = Vec::new();
    for (i, &(name, _, half)) in ROADS.iter().enumerate() {
        let file = format!("roads_{name}.bin");
        std::fs::write(ctx.out.join(&file), tris[i].to_sfl1()?)?;
        println!("  roads {name}: {:.0} km, {} triangles", km[i], tris[i].idx.len() / 3);
        out.push(json!({ "class": name, "file": file, "halfWidth": half, "km": km[i].round() }));
    }
    Ok(json!(out))
}

/// A ribbon of half-width `half` along `pts`, two vertices a point: mitred at bends (the miter
/// capped at 2.5 × `half`, so a hairpin does not spike), shared between neighbouring segments.
fn strip(t: &mut Tris, pts: &[[f64; 2]], half: f64) {
    let n = pts.len();
    let unit = |a: [f64; 2], b: [f64; 2]| {
        let (dx, dz) = (b[0] - a[0], b[1] - a[1]);
        let l = (dx * dx + dz * dz).sqrt().max(1e-9);
        [-dz / l, dx / l]
    };
    let base = t.pos.len() as u32;
    for i in 0..n {
        let a = if i > 0 { unit(pts[i - 1], pts[i]) } else { unit(pts[0], pts[1]) };
        let b = if i + 1 < n { unit(pts[i], pts[i + 1]) } else { a };
        let (mx, mz) = (a[0] + b[0], a[1] + b[1]);
        let ml = (mx * mx + mz * mz).sqrt();
        let m = if ml < 1e-6 { a } else { [mx / ml, mz / ml] };
        let k = (half / (m[0] * a[0] + m[1] * a[1]).max(0.4)).min(2.5 * half);
        let p = pts[i];
        t.pos.push([(p[0] + m[0] * k) as f32, (p[1] + m[1] * k) as f32]);
        t.pos.push([(p[0] - m[0] * k) as f32, (p[1] - m[1] * k) as f32]);
    }
    for i in 0..n as u32 - 1 {
        let (l0, r0, l1, r1) = (base + 2 * i, base + 2 * i + 1, base + 2 * i + 2, base + 2 * i + 3);
        t.idx.extend([l0, r0, r1, l0, r1, l1]);
    }
}

/// GET bytes with a few retries (the WMS is a public cache that sometimes times out).
fn get_bytes(a: &ureq::Agent, url: &str) -> Result<Vec<u8>> {
    let mut last = None;
    for attempt in 0..4 {
        if attempt > 0 {
            std::thread::sleep(Duration::from_secs(3 << attempt));
        }
        match a.get(url).call() {
            Ok(r) => {
                let mut b = Vec::new();
                match r.into_reader().read_to_end(&mut b) {
                    Ok(_) => return Ok(b),
                    Err(e) => last = Some(anyhow::Error::from(e)),
                }
            }
            Err(e) => {
                eprintln!("  GET failed ({e}), retrying");
                last = Some(e.into());
            }
        }
    }
    bail!("GET {url}: {}", last.unwrap())
}
