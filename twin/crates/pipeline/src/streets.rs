//! Street centrelines with a carriageway width, for the canal tool (web/canals.js): the browser
//! turns the streets at least as wide as the user asks into channels carved into the terrain grid,
//! where the flood fluid finds them. Writes web/data/<city>/streets.bin from the same OpenStreetMap
//! extract as the Hybrid streets (cache/<city>/osm_roads.json). See FORMAT.md "Streets".
//!
//! Width of a way, best source first:
//!   0  tagged: `width:carriageway`, else `width` (metres; OSM's convention is the carriageway)
//!   1  lanes:  `lanes` × the class's lane width (LANE_M)
//!   2  class:  the class's usual lane count (two, or one for one-way and link roads) × lane width;
//!              pedestrian streets PEDESTRIAN_M
//! Tunnels, bridges and areas are left out: a channel cannot be cut under a deck or into a square.

use crate::basemap::osm_roads;
use crate::city::Ctx;
use crate::geom::Proj;
use anyhow::Result;
use geo::{Coord, LineString, Simplify};

/// Classes that can carry a canal (drivable streets and pedestrian zones; not paths), in the order
/// of the class byte in streets.bin, with their lane width in metres (German design widths, RAA /
/// RASt 06: motorway 3.75, rural main road 3.5, collector 3.25, residential 2.75).
pub const CLASSES: &[(&str, f64)] = &[
    ("motorway", 3.75),
    ("motorway_link", 3.75),
    ("trunk", 3.5),
    ("trunk_link", 3.5),
    ("primary", 3.5),
    ("primary_link", 3.5),
    ("secondary", 3.25),
    ("secondary_link", 3.25),
    ("tertiary", 3.25),
    ("tertiary_link", 3.25),
    ("unclassified", 2.75),
    ("residential", 2.75),
    ("living_street", 2.75),
    ("service", 3.0),
    ("pedestrian", 0.0),
];
/// A pedestrian street with no width tag (no lanes to count).
const PEDESTRIAN_M: f64 = 5.0;
/// Widths outside this range (m) are tagging errors and fall back to lanes or the class.
const WIDTH_OK: std::ops::RangeInclusive<f64> = 1.5..=80.0;
const SIMPLIFY_M: f64 = 1.0;

/// A number at the start of a tag value: "7", "7.5", "7,5", "7 m", "2;3" (the first). Feet and
/// inches ("23'", "7 ft") are not read.
fn number(v: Option<&str>) -> Option<f64> {
    let v = v?.trim();
    if v.contains('\'') || v.contains('"') || v.contains("ft") {
        return None;
    }
    let head: String = v.chars().take_while(|c| c.is_ascii_digit() || *c == '.' || *c == ',').collect();
    head.replace(',', ".").parse().ok()
}

/// Carriageway width (m) and where it came from (0 tagged, 1 lanes, 2 class).
pub fn width(hw: &str, tags: &serde_json::Value) -> (f64, u8) {
    let s = |k: &str| tags[k].as_str();
    if let Some(w) = number(s("width:carriageway")).or(number(s("width"))).filter(|w| WIDTH_OK.contains(w)) {
        return (w, 0);
    }
    let lane = CLASSES.iter().find(|c| c.0 == hw).map_or(3.0, |c| c.1);
    if hw == "pedestrian" {
        return (PEDESTRIAN_M, 2);
    }
    if let Some(n) = number(s("lanes")).filter(|n| (1.0..=12.0).contains(n)) {
        return (n.round() * lane, 1);
    }
    let oneway = matches!(s("oneway"), Some("yes" | "1" | "-1" | "true"))
        || (hw.starts_with("motorway") && s("oneway") != Some("no"));
    let lanes = if hw.ends_with("_link") || hw == "service" {
        1.0
    } else if oneway {
        if matches!(hw, "motorway" | "trunk") { 2.0 } else { 1.0 }
    } else {
        2.0
    };
    (lanes * lane, 2)
}

pub fn run(ctx: &Ctx) -> Result<()> {
    if !crate::basemap::has_basemap(ctx.city.id) {
        println!("no basemap streets for {}: skipped", ctx.city.id);
        return Ok(());
    }
    let osm = osm_roads(ctx)?;
    let proj = Proj::new(ctx.city.origin);
    let (mut start, mut widths, mut class, mut source, mut pts) = (vec![0u32], Vec::new(), Vec::new(), Vec::new(), Vec::<[f32; 2]>::new());
    let mut km = [0.0f64; 3];
    for el in osm["elements"].as_array().into_iter().flatten() {
        let tags = &el["tags"];
        let Some(hw) = tags["highway"].as_str() else { continue };
        let Some(c) = CLASSES.iter().position(|c| c.0 == hw) else { continue };
        let not_no = |k: &str| tags[k].as_str().is_some_and(|v| v != "no");
        if not_no("tunnel") || not_no("bridge") || not_no("covered") || tags["area"] == "yes" {
            continue;
        }
        let line: LineString<f64> = el["geometry"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(|p| {
                let [x, z] = proj.fwd([p["lon"].as_f64()?, p["lat"].as_f64()?]);
                Some(Coord { x, y: z })
            })
            .collect();
        let line = line.simplify(SIMPLIFY_M);
        if line.0.len() < 2 {
            continue;
        }
        let (w, src) = width(hw, tags);
        let len: f64 = line.0.windows(2).map(|p| ((p[1].x - p[0].x).powi(2) + (p[1].y - p[0].y).powi(2)).sqrt()).sum();
        km[src as usize] += len / 1000.0;
        pts.extend(line.0.iter().map(|p| [p.x as f32, p.y as f32]));
        start.push(pts.len() as u32);
        widths.push(w as f32);
        class.push(c as u8);
        source.push(src);
    }
    let n = widths.len();
    let mut b = Vec::with_capacity(12 + 4 * (n + 1) + 4 * n + 8 * pts.len() + 2 * n);
    b.extend_from_slice(b"STR1");
    b.extend_from_slice(&(n as u32).to_le_bytes());
    b.extend_from_slice(&(pts.len() as u32).to_le_bytes());
    for v in &start {
        b.extend_from_slice(&v.to_le_bytes());
    }
    for v in &widths {
        b.extend_from_slice(&v.to_le_bytes());
    }
    for p in &pts {
        b.extend_from_slice(&p[0].to_le_bytes());
        b.extend_from_slice(&p[1].to_le_bytes());
    }
    b.extend_from_slice(&class);
    b.extend_from_slice(&source);
    std::fs::write(ctx.out.join("streets.bin"), &b)?;
    println!(
        "  streets: {n} ways, {} points; width tagged on {:.0} km, from lanes {:.0} km, by class {:.0} km",
        pts.len(),
        km[0],
        km[1],
        km[2]
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn widths() {
        assert_eq!(width("residential", &json!({"width": "7,5 m"})), (7.5, 0));
        assert_eq!(width("residential", &json!({"width": "7", "width:carriageway": "6"})), (6.0, 0));
        assert_eq!(width("primary", &json!({"width": "300"})), (7.0, 2));    // bad tag, two lanes
        assert_eq!(width("primary", &json!({"lanes": "4"})), (14.0, 1));
        assert_eq!(width("primary", &json!({"lanes": "2;3"})), (7.0, 1));
        assert_eq!(width("motorway", &json!({})), (7.5, 2));                  // one carriageway
        assert_eq!(width("secondary", &json!({"oneway": "yes"})), (3.25, 2));
        assert_eq!(width("residential", &json!({})), (5.5, 2));
        assert_eq!(width("service", &json!({})), (3.0, 2));
        assert_eq!(width("pedestrian", &json!({"lanes": "2"})), (5.0, 2));
        assert_eq!(width("residential", &json!({"width": "23'"})), (5.5, 2));
    }
}
