# The Potsdam twin: user guide and build

The 3D digital twin of the submission ([README](../README.md)). Start it from the repo root with `./cli.sh`; this page covers what each part of it shows, where its data comes from and how to rebuild it. Paths are from the repo root.

## Just look at it
The built Potsdam data (`twin/web/data/potsdam/`) and the threers renderer (`twin/web/threers{,-gl}/`) are committed, so no build is needed. You only need `python3`:
```sh
twin/web/serve.sh --static 8124     # http://localhost:8124/
```
Open it in a browser with WebGPU (recent Chrome, Edge or Safari). Add `?gl=1` to force the WebGL2 fallback; browsers without `navigator.gpu` switch to it on their own. Potsdam is the default city, so `?city=` is not needed.

With a Rust toolchain installed, `twin/web/serve.sh 8124` (no `--static`) builds and runs the API server, which adds `/api/v1` and stores marks in a local SQLite file it creates. If that build fails, it serves static files instead.

## Terrain
The ground is the LGB's DGM: a 1 m bare-earth model from airborne laser scanning (© GeoBasis-DE/LGB, dl-de/by-2-0). The WCS resamples it to a 10 m grid, 28–115 m above sea level. It replaced Copernicus GLO-30 (30 m), a surface model that also measures tree tops and roofs. Moving to the DGM lowered the buildings by 2.6 m on average.

The terrain reaches 5.1 km beyond the city's box on every side (`ground_margin_m` in `twin/crates/pipeline/src/city.rs`): 3001 × 3026 cells in 144 tiles, so the city sits in its landscape instead of ending at a hard edge. The buildings, hazards and scores cover the city alone, as before.

`dem` + `rebase` swap the terrain under the built city without a full rebuild: only each building's ground height in the packs changes. Gids, footprints, heights, layers and hazard numbers stay the same.

## Map, Satellite, Hybrid
The switch at the top right picks the ground under the buildings:
- **Map:** the colour scheme's flat land, water and parks, with hillshade.
- **Satellite:** aerial photos (DOP20c, © GeoBasis-DE/LGB, dl-de/by-2-0) draped on the terrain.
  - Each 2.6 km terrain tile first gets a coarse image from the repo: about 10 m a pixel, 3.8 MB for all 144 tiles. The 72 tiles over the city then get a sharper one within 7 km of the camera, about 2.5 m a pixel, 31 MB in all; the ring of neighbouring tiles round the city keeps the coarse image only.
  - The photos are shaded from the terrain, so hills and valleys read in them too.
  - Near the camera, the browser splits a 2.6 km tile into smaller pieces (1.3 km, 640 m, 320 m). Each piece fetches its own image straight from the LGB's WMS, which sends CORS headers. The 320 m pieces have about 0.3 m a pixel: single trees and cars show.
  - A piece is drawn at once with the best image already in, then swapped when its own arrives (about 2 s each, 6 at a time, nearest first). Only pieces in view fetch images.
  - Nothing is fetched until a photo mode is on. The sharpest level needs network access.
- **Hybrid:** the photos plus OpenStreetMap streets drawn on the ground: major roads in yellow, other streets in white, paths in beige.

The choice is remembered in the browser; `?basemap=satellite` (or `map`, `hybrid`) sets it in the URL. The data comes from `pipeline potsdam basemap` (see `twin/crates/pipeline/FORMAT.md`, "Basemap"). The photos are unlit and do not fade into the haze at a distance.

## PangeAI layers
A second row under Map / Satellite / Hybrid drapes the bonus model's data and every PangeAI grid in the repo on the terrain, under the buildings. A legend under the picker gives each layer's source, scale or classes, and the receipts it came from. Everything outside the city boundary (`39e8dfc8fa4b7d2c`) is dimmed.

| Layer | What | Receipts |
|---|---|---|
| **Sentinel-2 2025** | the image the bonus model reads: 10 m true colour, 2025-07-01 | `6c597a14529ecf56` |
| **Sentinel-2 2021** | the same tile, 2021-09-03: land bare now but not built then is a building site | `b0e5af4ee0ff9711` |
| **Land cover 10 m** | ESA WorldCover 2021, the class with the largest share of each 10 m cell | 12 `export_grid` boxes, `ece0443d8bdfb412` … `1608e6ea18d25b2f` |
| **Model finds** | the model's finds on the 2025 scene, with the 1-in-500 river flood and wildfire zones | `6c597a14529ecf56`, `3006536abf963ada` |
| **More layers…** | residents, built-up surface, building height; tree height, greenness, biomass carbon, surface water, elevation, slope; solar yield, sunshine, wind speed and power, cooling degree days, hot days; river flood 1-in-500/100/10, wildfire interface classes, landslide, liquefaction | `7c8cc0f11d6ada25`, `1d1ca4ffbeee2ad1`, `8226f15d36a4e2ca`, `3006536abf963ada` |

Continuous layers are coloured from their 2nd to 98th percentile inside the boundary (flood depth from 0 to its 99th), over the 2025 scene in grey. Climate layers (cooling degree days, hot days) are ~28 km cells, so they barely change across the city. Earthquake shaking is 0 everywhere in Potsdam and is left out.

`./cli.sh twinlayers` (`model/twin_layers.py`) cuts all of it to the terrain tiles: `twin/web/data/potsdam/model/layers.json` plus one image per tile and layer (10 m a pixel; the Sentinel-2, land cover and finds layers also at 5 m). No PangeAI calls. `?basemap=s2_2025` (or any layer id) picks one in the URL.

**◎ Finds** opens the bonus model's panel and draws what the rlx model found on the map, over any basemap, each class in its colour: buildings `#e63946`, liveable land (paved, streets, yards) `#8338ec`, building sites `#ffbe0b`, parks and green near homes `#06d6a0`. A lighter shade means confidence under 0.9.
- **Two models:** *Sentinel-2 · 10 m* (the 2025 and 2021 scenes) and *Aerial · 2 m* (the high-res version on the LGB's photos), switched in the panel.
- **Scorecard:** finds per class (each chip switches its class on or off), how many data the model never saw confirms, finds per hazard zone, and the held-out precision and recall per class. All of it updates as the **confidence slider** moves, and the map redraws with it.
- **Click a find**, where no building is, for its card: class, confidence, area, zones, what PangeAI's footprints, GHSL, greenness and tree height say there, the **H3 resolution-10 hexagons** it covers (the twin's and the design's hexes), and its receipts. Finds no independent data confirms are flagged. "See it" switches between what the model read and the aerial photo; the find stays outlined in cyan.
- **Judge 10** flies to ten random finds in turn, the way the judges check them; **The report's 10** replays the sample in `model/report.json`.

`model/twin_finds.py` (run by `./cli.sh twinlayers`) writes the shapes and cards: `twin/web/data/potsdam/model/finds.bin` and `twin/web/data/potsdam/model/finds.json`. `?finds` opens the panel from the URL.

To add another Sentinel-2 scene:
```sh
./cli.sh sentinel --year 2023                          # least cloudy scene of summer 2023
./cli.sh sentinel --start 2024-03-01 --end 2024-04-30  # any period up to 10 years
./cli.sh sentinel --list                               # the scenes pulled so far
```
`model/sentinel.py` asks `find_scenes` through `scripts/pangeai.py`, so the call and its receipt are logged. A period already asked for is not asked again. It saves the scene clipped to the city as `data/raw/scenes/<key>_<date>.tif` (10 m, UTM, the receipt in its tags), lists it in `model/scenes.json` and rebuilds the layers, so the twin gets a "Sentinel-2 <year>" button.

## Use the simulator
The **Hazards** tab opens on the simulator:
- **Scenarios:** river flood at 1-in-10, 1-in-100 and 1-in-500 years (the worst case), wildfire, and summer heat. Switch any of them on or off; **All on** / **All off** switch everything. With several on, a building takes the colour of the first one that reaches it (floods first, then heat, then wildfire).
- **Count hazards per building:** colours each building by how many of the three hazards reach it.
- **Impact:** what the scenarios that are on reach together: buildings, estimated residents, floor area, substations, the power plant, and km of power lines, railways and waterways. Under it are the judged resident counts from `check_city` (receipt `a1064478d4cc99c9`).
- **Live damage** (`twin/web/damage.js`), under the readout while a simulation runs. Each building knows the H3 hex it stands on (the `hex` column of `hazards.bin`), and the flood fluid and the fire post their state per hex a few times a second:
  - **River flood:** buildings under water now, split by depth (under 0.5 m, 0.5–1.5 m, deeper), the people in them and the peak, and the damage so far. Damage follows the deepest water each building has had, on JRC's European depth-damage curve for homes (Huizinga et al. 2017), times the building's footprint times €700/m² for structure and contents (our estimate). Only the flood's own land counts, as in the scored zone. With canals on, the same flood without canals is counted too, and the readout shows what the canals save.
  - **Wildfire:** buildings in the fire now, buildings reached, people moved out, and the value in the fire's path (floor area × €2,000/m² to rebuild, our estimate). The fire map says where fire can reach, not what burns down, so this is the value at stake, not a loss.
  - **In Redesign 2031,** the same water and fire are also counted on today's city, shown struck through, so the readout shows both cities under the same flood or fire as it spreads.
- **Infrastructure:** substations, power lines, the power plant, railways, waterways and protected areas, drawn on the ground. Each has its own switch.
- **2031 projects on the map** (`twin/web/overlay.js`, in Redesign 2031):
  - **Flood:** the 10 drainage pumping stations (blue squares with their m³/s, `pumps.json` from `scripts/twin_pumps.py`), the raised substations and the railway on embankments.
  - **Wildfire:** the 39 km sprinkler line along the forest edge (cyan) and its 33 pumps on batteries (teal), from `scripts/26_sprinklers.py --twin`. The fire itself honours the line: a hex the sprinklers wet catches at a tenth of the usual chance (`WET` in `twin/web/fire-sim.js`), and the readout counts the lightings the line held. The smoke-camera towers (slate triangles) and the firefighting water points (navy circles at open water, diamonds for buried tanks) come from `scripts/28_firesafe.py --twin`. `scripts/fire_compare.mjs` runs the same fire 10 times on today, the 2031 design, and the design with sprinklers (`data/projects/fire_sim.json`).
  - **Heat:** the 64 drinking and mist fountains (blue drops, each labelled with the people within 250 m), from `scripts/27_fountains.py --twin`.
- **Building card:** click a building for its estimated residents and every PangeAI value at its location, each with its receipt.

- **Streets into canals:** turns every street at least as wide as the slider says (3–20 m, carriageway width) into a canal across its whole carriageway, 0.5–5 m deep (slider). The canals are cut into the terrain grid itself, so the ground you see has them and the flood fluid finds them there. `?canals=8` turns them on at load for streets 8 m wide or wider. More in [Canals](#canals).

How the numbers are made (all in `twin/crates/pipeline/src/hazards.rs`):
- A building is in a zone when at least half of its 50 m cell is. The 1-in-100 and 1-in-10 floods count where the 1-in-500 zone holds and their own depth is over 0.
- **Residents** are estimated per building: each 50 m cell's 2025 population (GHSL) is shared among its buildings by floor area, weighted by use. People in a cell with no building go to the nearest buildings, up to 150 m away. The estimate lands within 3% of `check_city` for the worst-case flood (31,448 vs 32,484) and within 0.1% for wildfire (201,842 vs 201,632).
- **Heat** is a proxy: sealed ground × (1 − cooling from trees, water and other vegetation) over 150 m, from ESA WorldCover. Heat is not a scored zone here (10 hot days a year, under the 30-day rule).
- The pipeline writes `twin/web/data/potsdam/hazards.json` and `hazards.bin` (a per-building table), `infra_*.bin` (ground meshes) and generated layers in `twin/layers/potsdam/`. The browser computes each scenario's impact from these, so a redesigned city can be scored the same way.

## Canals
Code: `twin/web/canals.js`, the canal part of `flood-sim.js`, and `twin/crates/pipeline/src/streets.rs` (`pipeline potsdam streets` writes `streets.bin`).
- **Street widths** come from OpenStreetMap. Each street uses the first of these that exists: its tagged width (`width:carriageway`, else `width`), else its `lanes` × a lane width for its class (German design widths: 2.75 m on residential streets up to 3.75 m on motorways), else the usual lane count for its class. Of the 1,819 km of drivable streets, 108 km have a tagged width and 373 km a lane count; the rest use the class. The panel shows this split for the streets you pick. Tunnels and bridges are never carved.
- **Carving:** each terrain cell (10 m) is lowered by the canal depth × the share of the cell the canal covers, using 16 sample points per cell. So the carved volume in the grid matches the canals' real volume (about 4% less than length × width × depth, because where streets meet the overlap is counted once). A canal narrower than 10 m shows as a shallower, 10 m wide trough. The canal bed follows the slope of the street. The drawn tiles are meshed again, and a blue ribbon marks each canal.
- **Flood:** the fluid reads, for each H3 hex, the volume carved into that hex's cells and which hex edges a canal crosses. A hex fills its canals first: its water surface stays in the canal until the canals are full, and only water above that stands on the land. Water flows from hex to hex along a canal even while it is below ground. Over land it flows only once it stands above ground. JRC's flood brings each hex the same volume of water as before, so the canals lower the standing water by what they hold and carry it on downhill. Water in canals outside the flood's own zone stays there instead of draining away. When the flood is switched off, the canals empty too.
- **Comparison:** while canals are on, a second fluid runs the same flood without them. The panel shows flooded land with and without canals, and how much water the canals hold. The building and resident counts come from JRC's static maps and do not change with the canals.
- **What it does to Potsdam** (Node run on the committed data, after the fluid settles): streets ≥ 8 m (74 km), 2 m deep, carve 1.55 million m³, of which 1.2 million m³ lies inside the hex grid. That barely changes the flooded land in the 1-in-500 flood, which brings about 90 million m³. Every street ≥ 3 m (1,743 km), 5 m deep, carves 41 million m³ and cuts the flooded land of the 1-in-10 flood from 2,242 ha to 2,029 ha (−10%).

## Rebuild the data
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

## Rebuild the renderer (optional)
Only needed if you change threers itself. Clone [threers](https://github.com/eugenehp/threers), then run:
```sh
THREERS=/path/to/threers twin/web/sync-threers.sh
```
The committed renderer is the October build (`build-id` 1792107842). The latest threers (`c32b662`, 0.1.3) builds, but the twin draws only the sky with it, on WebGPU and WebGL2 alike. That build is kept in `twin/web/.threers-build/` (ignored by git). The pack parser's triangulator lives in `twin/web/vendor/Earcut.js`, because threers no longer ships `web/deps/Earcut.js`.

## Tests
```sh
cd twin && cargo test -p api -p tilefmt
node web/tools/shoot.cjs --city potsdam --port 8124   # screenshots, console errors, frame times
```
`shoot.cjs` needs the server running, a local Chrome, and `puppeteer-core`. By default it loads `puppeteer-core` from the threers checkout; set `PUPPETEER=/path/to/puppeteer-core` to use a different copy.

Every PangeAI call behind the data is in `log/calls.jsonl`, with its receipt.
