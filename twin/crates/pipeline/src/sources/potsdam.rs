//! Potsdam: Overture Maps buildings (OpenStreetMap, Microsoft ML, Esri)
//! inside the city boundary saved by PangeAI `find_place`
//! (`data/boundary/city.geojson` at the repo root, ref b9bd66a0cd971fbe).
//! No open building-year source is used yet, so every year is unknown.

use super::bay::{latest_release, overture_path, query_overture, Cols};
use super::http::agent;
use crate::city::Ctx;
use crate::geom::{centroid, PolyIndex};
use crate::model::*;
use crate::store::Writer;
use anyhow::{Context, Result};
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use rayon::prelude::*;
use serde_json::Value;
use std::path::PathBuf;

pub const ATTRIBUTION: &str = "City boundary: OpenStreetMap contributors via PangeAI find_place (ODbL). \
Terrain: Copernicus DEM GLO-30 (© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA)";

/// The PangeAI boundary, kept with the hackathon data (outside the twin's workspace).
fn boundary_path(ctx: &Ctx) -> PathBuf {
    ctx.root_cache().join("../../data/boundary/city.geojson")
}

pub fn fetch(ctx: &Ctx) -> Result<()> {
    let b = boundary_path(ctx);
    anyhow::ensure!(b.exists(), "{} missing: save the PangeAI boundary first", b.display());
    let release = latest_release(&agent(), ctx)?;
    query_overture(ctx, &release)?;
    Ok(())
}

pub fn join(ctx: &Ctx) -> Result<()> {
    let release = std::fs::read_to_string(ctx.cache.join("overture_release.txt")).context("run fetch first")?;
    let gj: Value = serde_json::from_str(&std::fs::read_to_string(boundary_path(ctx))?)?;
    let rings: Vec<Vec<[f64; 2]>> = gj["features"]
        .as_array()
        .into_iter()
        .flatten()
        .flat_map(|f| f["geometry"]["coordinates"].as_array().cloned().unwrap_or_default())
        .map(|r| r.as_array().into_iter().flatten().filter_map(|c| Some([c[0].as_f64()?, c[1].as_f64()?])).collect())
        .collect();
    let inside = PolyIndex::new(&rings);

    let reader = ParquetRecordBatchReaderBuilder::try_new(std::fs::File::open(overture_path(ctx, release.trim()))?)?
        .with_batch_size(100_000)
        .build()?;
    let (mut bs, mut rows) = (Vec::new(), 0usize);
    for batch in reader {
        let batch = batch?;
        rows += batch.num_rows();
        let cols = Cols::new(&batch)?;
        let out: Vec<Building> = (0..batch.num_rows())
            .into_par_iter()
            .filter_map(|i| {
                let parts = cols.wkb[i].and_then(super::bay::parse_wkb)?;
                inside.contains(centroid(&parts)).then(|| {
                    let mut b = cols.building(i, parts);
                    b.area = "Potsdam".into();
                    b
                })
            })
            .collect();
        bs.extend(out);
    }
    println!("footprints: {} inside the boundary (of {rows} in the bbox)", bs.len());

    let mut w = Writer::create(&ctx.joined())?;
    w.extend(bs)?;
    let n = w.finish()?;
    println!("wrote {n} buildings to {}", ctx.joined().display());
    Ok(())
}
