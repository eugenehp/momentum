//! `rebase`: stand the buildings of an already built city on a new terrain model, without
//! rebuilding it. Rewrites each building's ground elevation (`base`, the same for all its parts:
//! the lowest DEM height under its outer rings, as `tiles` does) in the packs in place, and the
//! tiles' `maxH` in index.json. Run after `dem` (cache/<city>/dem.bin). Everything else (gids,
//! footprints, heights, attributes, layers, hazards) stays as it was.

use crate::city::Ctx;
use crate::ground::Dem;
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::collections::HashMap;

pub fn run(ctx: &Ctx) -> Result<()> {
    let dem = Dem::load(&ctx.cache.join("dem.bin"))?.context("run `dem` first")?;
    let index_path = ctx.out.join("index.json");
    let mut index: Value = serde_json::from_str(&std::fs::read_to_string(&index_path)?)?;
    let mut packs: HashMap<String, Vec<u8>> = HashMap::new();
    let (mut moved, mut kept, mut total, mut shift) = (0usize, 0usize, 0usize, 0f64);
    for t in index["tiles"].as_array_mut().context("index.json: tiles")? {
        let file = t["file"].as_str().context("tile file")?.to_string();
        let (off, len) = (t["offset"].as_u64().context("offset")? as usize, t["length"].as_u64().context("length")? as usize);
        let pack = match packs.entry(file.clone()) {
            std::collections::hash_map::Entry::Occupied(e) => e.into_mut(),
            std::collections::hash_map::Entry::Vacant(e) => e.insert(std::fs::read(ctx.out.join(&file))?),
        };
        let mut tl = tilefmt::decode(&pack[off..off + len])?;
        let [ox, oz] = tl.origin.map(|v| v as f64);
        let mut max_h = 0f32;
        for b in 0..tl.n_buildings() {
            let parts = tl.part_start[b] as usize..tl.part_start[b + 1] as usize;
            let ground = parts
                .clone()
                .flat_map(|p| {
                    let r = tl.ring_start[p] as usize;
                    tl.vert_start[r] as usize..tl.vert_start[r + 1] as usize
                })
                .filter_map(|v| dem.at(ox + tl.xz[2 * v] as f64 / 10.0, oz + tl.xz[2 * v + 1] as f64 / 10.0))
                .reduce(f32::min);
            total += 1;
            match ground {
                Some(g) => {
                    let g = (g * 10.0).round() / 10.0;
                    shift += (g - tl.base[parts.start]) as f64;
                    for p in parts.clone() {
                        tl.base[p] = g;
                    }
                    moved += 1;
                }
                None => kept += 1,
            }
            for p in parts {
                max_h = max_h.max(tl.base[p] + tl.height[p]);
            }
        }
        let blob = tilefmt::encode(&tl);
        ensure!(blob.len() == len, "tile {}: {} bytes after rebase, was {len}", t["id"], blob.len());
        pack[off..off + len].copy_from_slice(&blob);
        t["maxH"] = json!((max_h as f64 * 10.0).round() / 10.0);
    }
    for (file, bytes) in &packs {
        std::fs::write(ctx.out.join(file), bytes)?;
    }
    std::fs::write(&index_path, serde_json::to_string(&index)?)?;
    println!(
        "rebase: {moved} of {total} buildings on the new terrain (mean shift {:+.2} m), {kept} outside it kept",
        shift / moved.max(1) as f64
    );
    Ok(())
}
