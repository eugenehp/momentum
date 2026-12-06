# Utopia vs the Earth: Potsdam

*Build Hard or Die Trying* hackathon, TUM.ai Summit.

- **Twin:** run `./cli.sh`, see [Run the twin](#run-the-twin)
- **Film:** _coming_

## Locks
Potsdam (boundary `b9bd66a0cd971fbe`, 188 km²): **203,777 residents** in 2025, all housed in the plan. Two hazards over threshold: **river flood** and **wildfire**. Receipt `a1064478d4cc99c9`, details in [log/baseline.md](log/baseline.md).

## Hazard-proof (30)
**Plan for re-scoring:** shapes ref **`d449d018933a16af`**, saved with `save_shapes` in 4 appended batches (receipts `f3b6aa47fa836d9e`, `7a659b0a39fd87ef`, `8330ebd1881abc96`, `2d74797c77dc12e2`). The GeoJSON is [data/projects/design_v2.geojson](data/projects/design_v2.geojson). It covers the whole city: 165 parts that stay and 14 new quarters, 179 shapes in all. Each shape carries `residents` and `built_m2`, where `built_m2` is the building footprint, as in GHSL. The residents add up to 203,776, so everyone is housed. Emptied areas are left out.

We judged the plan with `read_sites` at the worst-case layers: 23 pages, starting with receipt `3909162095bb1f12`. All receipts are in [data/projects/design.json](data/projects/design.json). "Today" comes from `check_city` (receipt `a1064478d4cc99c9`).

| Hazard | Residents in zone today | In the plan | Footprint in zone today | In the plan |
|---|---:|---:|---:|---:|
| River flood, 1-in-500 | 32,484 | **10** (−99.97%) | 2,121,424 m² | **701 m²** |
| Wildfire (WUI 2020 + 2017–24 burns) | 201,632 | **121,359** (−40%) | 11,499,881 m² | **5,697,562 m²** |

`check_city` puts 0 residents in the quake, liquefaction, landslide and hot-days zones, and gives no number for coastal flood. The plan does not put anyone into those zones. The wildfire zone stays fixed in the re-run, so firebreaks would not change the wildfire number. People were therefore moved out of the forest edge rather than protected with firebreaks.

`python3 scripts/22_judge_design.py --from-log` rebuilds `design.json` from the logged replies and makes no new calls.

## Smart (15)
_Power, transit, shade, shelters: coming._

## Sustainable (15)
_Coming._

## Flair (40)
_Coming._

## Bonus model
_Coming._

## Where the data runs out
_Coming._

## Run the twin

### One command
```sh
./cli.sh            # serve the committed build on http://localhost:8124/ and open it
./cli.sh api        # same, with the Rust API server (/api/v1, marks)
./cli.sh build      # rebuild all Potsdam data, then serve
./cli.sh hazards    # rebuild only the hazard layers, then serve
./cli.sh test       # Rust tests + headless-Chrome check
./cli.sh help
```
`PORT=9000 ./cli.sh` changes the port; `OPEN=0` skips opening the browser. Before a command runs, `cli.sh` checks that the tools it needs are installed. The sections below cover what each command does.

### Just look at it
The built Potsdam data (`twin/web/data/potsdam/`) and the threers renderer (`twin/web/threers{,-gl}/`) are committed, so no build is needed. You only need `python3`:
```sh
twin/web/serve.sh --static 8124     # http://localhost:8124/
```
Open it in a browser with WebGPU (recent Chrome, Edge or Safari). Add `?gl=1` to force the WebGL2 fallback; browsers without `navigator.gpu` switch to it on their own. Potsdam is the default city, so `?city=` is not needed.

With a Rust toolchain installed, `twin/web/serve.sh 8124` (no `--static`) builds and runs the API server, which adds `/api/v1` and stores marks in a local SQLite file it creates. If that build fails, it serves static files instead.

### Terrain
The ground is the LGB's DGM: a 1 m bare-earth model from airborne laser scanning (© GeoBasis-DE/LGB, dl-de/by-2-0). The WCS resamples it to a 10 m grid, 28–115 m above sea level. It replaced Copernicus GLO-30 (30 m), a surface model that also measures tree tops and roofs. Moving to the DGM lowered the buildings by 2.6 m on average.

`dem` + `rebase` swap the terrain under the built city without a full rebuild: only each building's ground height in the packs changes. Gids, footprints, heights, layers and hazard numbers stay the same.

### Map, Satellite, Hybrid
The switch at the top right picks the ground under the buildings:
- **Map:** the colour scheme's flat land, water and parks, with hillshade.
- **Satellite:** aerial photos (DOP20c, © GeoBasis-DE/LGB, dl-de/by-2-0) draped on the terrain.
  - Each 2.6 km terrain tile first gets a coarse image from the repo: about 10 m a pixel, 1.6 MB for the whole city. Tiles within 7 km of the camera then get a sharper one, about 2.5 m a pixel, 28 MB in all.
  - The photos are shaded from the terrain, so hills and valleys read in them too.
  - Near the camera, the browser splits a 2.6 km tile into smaller pieces (1.3 km, 640 m, 320 m). Each piece fetches its own image straight from the LGB's WMS, which sends CORS headers. The 320 m pieces have about 0.3 m a pixel: single trees and cars show.
  - A piece is drawn at once with the best image already in, then swapped when its own arrives (about 2 s each, 6 at a time, nearest first). Only pieces in view fetch images.
  - Nothing is fetched until a photo mode is on. The sharpest level needs network access.
- **Hybrid:** the photos plus OpenStreetMap streets drawn on the ground: major roads in yellow, other streets in white, paths in beige.

The choice is remembered in the browser; `?basemap=satellite` (or `map`, `hybrid`) sets it in the URL. The data comes from `pipeline potsdam basemap` (see `twin/crates/pipeline/FORMAT.md`, "Basemap"). The photos are unlit and do not fade into the haze at a distance.

### Use the simulator
The **Hazards** tab opens on the simulator:
- **Scenarios:** river flood at 1-in-10, 1-in-100 and 1-in-500 years (the worst case), wildfire, and summer heat. Switch any of them on or off; **All on** / **All off** switch everything. With several on, a building takes the colour of the first one that reaches it (floods first, then heat, then wildfire).
- **Count hazards per building:** colours each building by how many of the three hazards reach it.
- **Impact:** what the scenarios that are on reach together: buildings, estimated residents, floor area, substations, the power plant, and km of power lines, railways and waterways. Under it are the judged resident counts from `check_city` (receipt `a1064478d4cc99c9`).
- **Infrastructure:** substations, power lines, the power plant, railways, waterways and protected areas, drawn on the ground. Each has its own switch.
- **Building card:** click a building for its estimated residents and every PangeAI value at its location, each with its receipt.

- **Streets into canals:** turns every street at least as wide as the slider says (3–20 m, carriageway width) into a canal across its whole carriageway, 0.5–5 m deep (slider). The canals are cut into the terrain grid itself, so the ground you see has them and the flood fluid finds them there. `?canals=8` turns them on at load for streets 8 m wide or wider. More in [Canals](#canals).

How the numbers are made (all in `twin/crates/pipeline/src/hazards.rs`):
- A building is in a zone when at least half of its 50 m cell is. The 1-in-100 and 1-in-10 floods count where the 1-in-500 zone holds and their own depth is over 0.
- **Residents** are estimated per building: each 50 m cell's 2025 population (GHSL) is shared among its buildings by floor area, weighted by use. People in a cell with no building go to the nearest buildings, up to 150 m away. The estimate lands within 3% of `check_city` for the worst-case flood (31,448 vs 32,484) and within 0.1% for wildfire (201,842 vs 201,632).
- **Heat** is a proxy: sealed ground × (1 − cooling from trees, water and other vegetation) over 150 m, from ESA WorldCover. Heat is not a scored zone here (10 hot days a year, under the 30-day rule).
- The pipeline writes `twin/web/data/potsdam/hazards.json` and `hazards.bin` (a per-building table), `infra_*.bin` (ground meshes) and generated layers in `twin/layers/potsdam/`. The browser computes each scenario's impact from these, so a redesigned city can be scored the same way.

### Canals
Code: `twin/web/canals.js`, the canal part of `flood-sim.js`, and `twin/crates/pipeline/src/streets.rs` (`pipeline potsdam streets` writes `streets.bin`).
- **Street widths** come from OpenStreetMap. Each street uses the first of these that exists: its tagged width (`width:carriageway`, else `width`), else its `lanes` × a lane width for its class (German design widths: 2.75 m on residential streets up to 3.75 m on motorways), else the usual lane count for its class. Of the 1,819 km of drivable streets, 108 km have a tagged width and 373 km a lane count; the rest use the class. The panel shows this split for the streets you pick. Tunnels and bridges are never carved.
- **Carving:** each terrain cell (10 m) is lowered by the canal depth × the share of the cell the canal covers, using 16 sample points per cell. So the carved volume in the grid matches the canals' real volume (about 4% less than length × width × depth, because where streets meet the overlap is counted once). A canal narrower than 10 m shows as a shallower, 10 m wide trough. The canal bed follows the slope of the street. The drawn tiles are meshed again, and a blue ribbon marks each canal.
- **Flood:** the fluid reads, for each H3 hex, the volume carved into that hex's cells and which hex edges a canal crosses. A hex fills its canals first: its water surface stays in the canal until the canals are full, and only water above that stands on the land. Water flows from hex to hex along a canal even while it is below ground. Over land it flows only once it stands above ground. JRC's flood brings each hex the same volume of water as before, so the canals lower the standing water by what they hold and carry it on downhill. Water in canals outside the flood's own zone stays there instead of draining away. When the flood is switched off, the canals empty too.
- **Comparison:** while canals are on, a second fluid runs the same flood without them. The panel shows flooded land with and without canals, and how much water the canals hold. The building and resident counts come from JRC's static maps and do not change with the canals.
- **What it does to Potsdam** (Node run on the committed data, after the fluid settles): streets ≥ 8 m (74 km), 2 m deep, carve 1.55 million m³, of which 1.2 million m³ lies inside the hex grid. That barely changes the flooded land in the 1-in-500 flood, which brings about 90 million m³. Every street ≥ 3 m (1,743 km), 5 m deep, carves 41 million m³ and cuts the flooded land of the 1-in-10 flood from 2,242 ha to 2,029 ha (−10%).

### Rebuild the data
Needs Rust (stable), the [`duckdb`](https://duckdb.org) CLI on `PATH` (`brew install duckdb`) and network access (Overture Maps buildings, the LGB's DGM terrain and aerial imagery, OpenStreetMap streets). It also reads the PangeAI exports already in the repo: `data/boundary/city.geojson`, `data/raw/grids/*.tif` and `data/raw/features/*.geojson`.
```sh
cd twin
cargo run --release -p pipeline -- potsdam all      # fetch, join, years, ground, basemap, streets, tiles, layers, verify, compress
cargo run --release -p pipeline -- potsdam basemap  # aerial imagery + streets only (after ground)
cargo run --release -p pipeline -- potsdam streets  # street centrelines + widths for the canals (streets.bin)
cargo run --release -p pipeline -- potsdam dem      # the terrain alone (no duckdb needed) ...
cargo run --release -p pipeline -- potsdam rebase   # ... then stand the built buildings on it
cargo run --release -p pipeline -- potsdam layers   # hazard layers only (after new PangeAI exports)
cargo run --release -p pipeline -- potsdam compress # rerun after any step that rewrites web/data/potsdam/
```
Downloads are cached in `twin/cache/`. The steps run in the order listed above, and each one can be run on its own.

### Rebuild the renderer (optional)
Only needed if you change threers itself. Clone [threers](https://github.com/eugenehp/threers), then run:
```sh
THREERS=/path/to/threers twin/web/sync-threers.sh
```
The committed renderer is the October build (`build-id` 1792107842). The latest threers (`c32b662`, 0.1.3) builds, but the twin draws only the sky with it, on WebGPU and WebGL2 alike. That build is kept in `twin/web/.threers-build/` (ignored by git). The pack parser's triangulator lives in `twin/web/vendor/Earcut.js`, because threers no longer ships `web/deps/Earcut.js`.

### Tests
```sh
cd twin && cargo test -p api -p tilefmt
node web/tools/shoot.cjs --city potsdam --port 8124   # screenshots, console errors, frame times
```
`shoot.cjs` needs the server running, a local Chrome, and `puppeteer-core`. By default it loads `puppeteer-core` from the threers checkout; set `PUPPETEER=/path/to/puppeteer-core` to use a different copy.

Every PangeAI call behind the data is in `log/calls.jsonl`, with its receipt.

## Repo map
| Path | What |
|---|---|
| `cli.sh` | Run, rebuild and test the twin (`./cli.sh help`) |
| `data/boundary/` | City boundary and every saved ref |
| `data/raw/grids/` | PangeAI rasters at 50 m: hazards, land cover, people and land, energy and climate |
| `data/raw/features/` | PangeAI features: substations, power lines, power plants, railways, waterways, protected areas |
| `data/derived/` | Our own computed data (made by `scripts/`; empty for now) |
| `data/projects/` | Every project with its numbers and receipts (coming) |
| `log/calls.jsonl` | Every tool call with its `call_id` |
| `scripts/` | Pipeline, numbered in run order (empty for now) |
| `twin/` | The 3D digital twin (static site) |
| `model/` | Bonus satellite model |
| `film/` | One-minute film |
