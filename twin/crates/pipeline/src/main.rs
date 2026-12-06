//! Building-by-building city data pipeline.
//!
//! cargo run --release -p pipeline -- <city> <fetch|join|years|ground|basemap|streets|tiles|layers|verify|compress|all>
//!
//!   fetch  -> cache/<city>/...           (raw downloads, resumable)
//!   join   -> cache/<city>/joined.bin    (common Building records)
//!   years  -> cache/<city>/buildings.bin (cleaned year/height/floors/period)
//!   design -> cache/<city>/buildings.bin (the redesign: vacated buildings demolished, new quarters; Potsdam only)
//!   ground -> web/data/<city>/{terrain.json, terrain/*.bin, land.bin, water.bin, parks.bin}
//!   basemap -> web/data/<city>/{basemap.json, imagery/*/*.jpg, roads_*.bin} (cities with imagery)
//!   streets -> web/data/<city>/streets.bin (street centrelines + widths for the canal tool; same cities)
//!   tiles  -> web/data/<city>/{index.json, r*.bin, attrs/*.json, FORMAT.md}
//!   layers -> layers/<city>/*.json (generated), web/data/<city>/{layers.json, layers.bin}
//!   verify    re-reads web/data/<city> and checks invariants
//!
//! Not part of `all`, for swapping the terrain under a built city:
//!   dem    -> the terrain alone (as in `ground`), without land / water / parks
//!   rebase    stands the built buildings on cache/<city>/dem.bin (packs + index.json in place)
//!   compress  writes .br/.gz next to the city's data files (for the API server)
//!
//! cargo run --release -p pipeline -- site [--out DIR] [--cities a,b] [--include-local]
//!
//!   site   -> site/ (the static site for GitHub Pages: app, gzipped binaries, publishable cities)

mod basemap;
mod compress;
mod datacenters;
mod design;
mod city;
mod classify;
mod geom;
mod hazards;
mod ground;
mod landmarks;
mod layers;
mod model;
mod parts;
mod rebase;
mod neurotech;
mod site;
mod sources;
mod store;
mod streets;
mod tiles;
mod verify;
mod years;

use anyhow::{bail, Result};
use city::Ctx;
use std::time::Instant;

fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.first().map(String::as_str) == Some("site") {
        return site::run(&args[1..]);
    }
    let (Some(city), Some(step)) = (args.first(), args.get(1)) else {
        bail!("usage: pipeline <city> <fetch|join|years|ground|basemap|streets|tiles|layers|verify|compress|all|dem|rebase>, or pipeline site [--out DIR] [--cities a,b] [--include-local]");
    };
    let ctx = Ctx::new(city)?;
    let t0 = Instant::now();
    let run = |name: &str, f: fn(&Ctx) -> Result<()>| -> Result<()> {
        let t = Instant::now();
        println!("== {} {name}", ctx.city.id);
        f(&ctx)?;
        println!("== {} {name} done in {:.1}s\n", ctx.city.id, t.elapsed().as_secs_f64());
        Ok(())
    };
    let steps: &[(&str, fn(&Ctx) -> Result<()>)] = &[
        ("fetch", ctx.city.fetch),
        ("join", ctx.city.join),
        ("years", years::run),
        ("design", design::run),
        ("ground", ground::run),
        ("basemap", basemap::run),
        ("streets", streets::run),
        ("tiles", tiles::run),
        ("layers", layers::run),
        ("verify", verify::run),
        ("compress", compress::run),
    ];
    let extra: &[(&str, fn(&Ctx) -> Result<()>)] = &[("dem", ground::dem_only), ("rebase", rebase::run)];
    match steps.iter().chain(extra).find(|(n, _)| n == step) {
        Some((n, f)) => run(n, *f)?,
        None if step == "all" => {
            for (n, f) in steps {
                run(n, *f)?;
            }
        }
        None => bail!("unknown step {step:?}"),
    }
    println!("total {:.1}s", t0.elapsed().as_secs_f64());
    Ok(())
}
