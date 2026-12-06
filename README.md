# Utopia vs the Earth: Potsdam

*Build Hard or Die Trying* hackathon, TUM.ai Summit.

- **Twin:** run `./cli.sh`, see [Run the twin](#run-the-twin)
- **Film:** _coming_

## Locks
Potsdam (boundary `b9bd66a0cd971fbe`, 188 km²): **203,777 residents** in 2025, all housed in the plan. Two hazards over threshold: **river flood** and **wildfire**. Receipt `a1064478d4cc99c9`, details in [log/baseline.md](log/baseline.md).

## Hazard-proof (30)
_Before/after table per hazard: coming._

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

With a Rust toolchain installed, `twin/web/serve.sh 8124` (no `--static`) builds and runs the API server, which adds `/api/v1` and stores marks in `twin/marks.sqlite`. If that build fails, it serves static files instead.

### Use the simulator
The **Hazards** tab opens on the simulator:
- **Scenarios:** river flood at 1-in-10, 1-in-100 and 1-in-500 years (the worst case), wildfire, and summer heat. Switch any of them on or off; **All on** / **All off** switch everything. With several on, a building takes the colour of the first one that reaches it (floods first, then heat, then wildfire).
- **Count hazards per building:** colours each building by how many of the three hazards reach it.
- **Impact:** what the scenarios that are on reach together: buildings, estimated residents, floor area, substations, the power plant, and km of power lines, railways and waterways. Under it are the judged resident counts from `check_city` (receipt `a1064478d4cc99c9`).
- **Infrastructure:** substations, power lines, the power plant, railways, waterways and protected areas, drawn on the ground. Each has its own switch.
- **Building card:** click a building for its estimated residents and every PangeAI value at its location, each with its receipt.

How the numbers are made (all in `twin/crates/pipeline/src/hazards.rs`):
- A building is in a zone when at least half of its 50 m cell is. The 1-in-100 and 1-in-10 floods count where the 1-in-500 zone holds and their own depth is over 0.
- **Residents** are estimated per building: each 50 m cell's 2025 population (GHSL) is shared among its buildings by floor area, weighted by use. People in a cell with no building go to the nearest buildings, up to 150 m away. The estimate lands within 3% of `check_city` for the worst-case flood (31,448 vs 32,484) and within 0.1% for wildfire (201,842 vs 201,632).
- **Heat** is a proxy: sealed ground × (1 − cooling from trees, water and other vegetation) over 150 m, from ESA WorldCover. Heat is not a scored zone here (10 hot days a year, under the 30-day rule).
- The pipeline writes `twin/web/data/potsdam/hazards.json` and `hazards.bin` (a per-building table), `infra_*.bin` (ground meshes) and generated layers in `twin/layers/potsdam/`. The browser computes each scenario's impact from these, so a redesigned city can be scored the same way.

### Rebuild the data
Needs Rust (stable), the [`duckdb`](https://duckdb.org) CLI on `PATH` (`brew install duckdb`) and network access (Overture Maps buildings, Copernicus DEM). It also reads the PangeAI exports already in the repo: `data/boundary/city.geojson`, `data/raw/grids/*.tif` and `data/raw/features/*.geojson`.
```sh
cd twin
cargo run --release -p pipeline -- potsdam all      # fetch, join, years, ground, tiles, layers, verify, compress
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
