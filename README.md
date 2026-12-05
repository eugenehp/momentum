# Utopia vs the Earth: Potsdam

*Build Hard or Die Trying* hackathon, TUM.ai Summit.

- **Twin:** _coming_
- **Film:** _coming_

## Locks
Potsdam (boundary `b9bd66a0cd971fbe`, 188 km²): **203,777 residents** in 2025, all housed in the plan. Two hazards over threshold: **river flood** and **wildfire**. Receipt `a1064478d4cc99c9`, details in [log/baseline.md](log/baseline.md).

## Hazard-proof (30)
_Before/after table per hazard: coming._

## Smart (15)
_Power, transit, shade, shelters: see [PROJECTS.md](PROJECTS.md)._

## Sustainable (15)
_Coming._

## Flair (40)
_Coming._

## Bonus model
_Coming._

## Where the data runs out
_Coming._

## Run the twin
```sh
cd twin
cargo run --release -p pipeline -- potsdam all   # buildings, terrain, tiles, hazard layers
web/serve.sh --static 8124                        # http://localhost:8124/
```
Hazard layers are built by `twin/crates/pipeline/src/hazards.rs` from `data/raw/grids/hazards_50m.tif` (PangeAI `export_grid` `3006536abf963ada`). A building is in a zone when at least half of its 50 m cell is.

## Repo map
| Path | What |
|---|---|
| `data/boundary/` | City boundary and every saved ref |
| `data/raw/` | PangeAI exports, untouched |
| `data/derived/` | Our own computed data (made by `scripts/`) |
| `data/projects/projects.json` | Every project with its numbers and receipts |
| `log/calls.jsonl` | Every tool call with its `call_id` |
| `scripts/` | Pipeline, numbered in run order |
| `twin/` | The 3D digital twin (static site) |
| `model/` | Bonus satellite model |
| `film/` | One-minute film |
