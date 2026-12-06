# Utopia vs the Earth: Potsdam

*Build Hard or Die Trying* hackathon, TUM.ai Summit. **Team Ambrosia.** PangeAI organization: **porefi's Organization** (`xs7qGyuoFBWAOuFuKx6U92P1jdriWhNS`), where every call below was made.

- **Plan for re-scoring:** shapes ref `d449d018933a16af`, GeoJSON [data/projects/design_v2.geojson](data/projects/design_v2.geojson) (see [Hazard-proof](#hazard-proof-30))
- **Twin:** run `./cli.sh`, see [Run the twin](#run-the-twin)
- **Film:** [film/potsdam-vs-the-earth.zip](film/) (one minute, MP4)
- **Every PangeAI ID, step by step:** [log/RECEIPTS.md](log/RECEIPTS.md), each receipt with what it was for, its arguments, its raw reply, its verified re-run and where the repo cites it
- **Every PangeAI call:** [log/calls.jsonl](log/calls.jsonl) (arguments, raw replies in `log/raw/`, re-runs in `log/verified/`) and [pangeai_ids.txt](pangeai_ids.txt)
- **Check it all:** `./cli.sh validate` holds the repo to the brief, rule by rule

The results sections below between `report:` markers are written by `./cli.sh report` (`scripts/report.py`) from verified receipts only; `./cli.sh report --check` fails if anyone edits a number by hand.

## Locks
<!-- report:locks -->
Potsdam (boundary `b9bd66a0cd971fbe`, 188 km²): **203,777 residents** in 2025, all housed in the plan. 2 hazards over the threshold: **river flood** and **wildfire**. Receipt `a1064478d4cc99c9`, details in [log/baseline.md](log/baseline.md).
<!-- /report:locks -->

## Hazard-proof (30)
<!-- report:hazard -->
**Plan for re-scoring:** shapes ref **`b49d3f761dceffdb`**, saved with `save_shapes` in 4 appended batches (receipts `ceeac1acecdbec73`, `1b7dbcfb5c4b778d`, `aef5954734e12995`, `beabed846ba5dfd2`). GeoJSON: [data/projects/design_v2.geojson](data/projects/design_v2.geojson). It is the whole city: 14 new quarter parts, 166 staying city parts, each with `residents` and `built_m2` (building footprint, the GHSL measure). Residents placed: 203,776 of 203,777, so everyone stays. Emptied land is left out.

Judged with `read_sites` at the worst-case layers (23 pages, receipts in [data/projects/design.json](data/projects/design.json), first `a1684b8d7c7f52b9`); today from `check_city` (`a1064478d4cc99c9`).

| Hazard | Residents in zone today | In the plan | Footprint in zone today | In the plan |
|---|---:|---:|---:|---:|
| River flood, 1-in-500 | 32,484 | **0** (−100%) | 2,121,424 m² | **2 m²** (−99.9999%) |
| Wildfire (WUI 2020 + 2017–24 burns) | 201,632 | **121,168** (−39.9%) | 11,499,881 m² | **5,686,752 m²** (−50.5%) |

No one moves into another zone: `check_city` has 0 residents in quake_pga, liquefaction, landslide, hot_days today, and the new quarters sit outside all of them. flood_coast: no number (inland).
<!-- /report:hazard -->

The wildfire zone is fixed in the judges' re-run (WUI 2020 + 2017–24 burns), so firebreaks would not change its number: people move away from the forest edge instead, and the forest stays (clearing it would cost the Sustainable score). Rebuild the table's inputs without calls: `./cli.sh judge --from-log`.

## Smart (15)
<!-- report:smart -->
Every number below comes from a receipt or from a named step in [scripts/23_projects.py](scripts/23_projects.py); assumptions are in [data/projects/assumptions.json](data/projects/assumptions.json), the full list in [PROJECTS.md](PROJECTS.md).

**Demand, sized for the hottest years.** Everyone's household power plus cooling in the 2041-2060 heat, the peak met by heat pumps at COP 3.

| | Value | From |
|---|---:|---|
| cooling degree days a year, 2041-2060 | 606 °C·days | `ceb76eb93d0a927a` |
| days a year above 35 °C, 2041-2060 | 10.1 days | `ceb76eb93d0a927a` |
| residents to supply | 203,777 people | `a1064478d4cc99c9` |
| cooling electricity per resident | 194 kWh a year | `ceb76eb93d0a927a` |
| demand a year | 345 GWh | `a1064478d4cc99c9`; `ceb76eb93d0a927a` |
| peak cooling load | 109 MW electric | `a1064478d4cc99c9` |

**Solar roofs on the 14 new quarters.** Every roof of the new quarters carries panels; the quarters sit on farmland where the solar atlas gives 3.00 kWh/kWp a day.

| | Value | From |
|---|---:|---|
| roof area of the quarters | 638,694 m² | data/projects/design_v2.geojson |
| panels | 76.6 MWp | data/projects/design_v2.geojson |
| power a year | 83.9 GWh | `2d8ba05422b44b40`; `c1090e3412edf671`; `540d8c6462db54d9` |

14 sites in [data/projects/power.geojson](data/projects/power.geojson), each read with `read_sites` (`2d8ba05422b44b40`).

**Solar on 30 % of today's roofs.** Retrofit on the city that stays: today's built surface from GHSL.

| | Value | From |
|---|---:|---|
| built surface of the staying city | 914,517 m² | `7c8cc0f11d6ada25` |
| panels | 32.9 MWp | `7c8cc0f11d6ada25` |
| power a year | 35.5 GWh | `7c8cc0f11d6ada25`; `8226f15d36a4e2ca` |

**Agrivoltaic parks on the sunniest safe farmland.** Res-9 hexes (10.5 ha) that are at least 80 % cropland, outside both hazard zones and protected areas, ranked by the solar atlas; panels stand on stilts, so the land stays farmed and green.

| | Value | From |
|---|---:|---|
| panels | 26.2 MWp | `1ed59a5c07436cf3`; `77e4b84967276e9c`; `b10a0172c749fbf0` |
| power a year | 28.6 GWh | `1ed59a5c07436cf3`; `77e4b84967276e9c`; `b10a0172c749fbf0` |

7 sites in [data/projects/power.geojson](data/projects/power.geojson), each read with `read_sites` (`1ed59a5c07436cf3`, `77e4b84967276e9c`).

**4 wind turbines where the wind atlas is strongest.** Cells with the most wind power at 100 m that are at least 1 km from every 2031 home, outside protected areas, water and the flood.

| | Value | From |
|---|---:|---|
| turbines | 20.0 MW | data/projects/assumptions.json |
| power a year | 61.7 GWh | `1ed59a5c07436cf3`; `77e4b84967276e9c`; `b10a0172c749fbf0` |

4 sites in [data/projects/power.geojson](data/projects/power.geojson), each read with `read_sites` (`77e4b84967276e9c`, `b10a0172c749fbf0`).

**The balance, and storage for the hot evenings.** Local supply against the year's demand; solar meets the cooling peak in the afternoon, the batteries carry it after sunset, and the grid links take the rest.

| | Value | From |
|---|---:|---|
| local supply a year | 210 GWh | `1ed59a5c07436cf3`; `77e4b84967276e9c`; `b10a0172c749fbf0`; `2d8ba05422b44b40`; `c1090e3412edf671`; `540d8c6462db54d9` |
| demand a year | 345 GWh | `ceb76eb93d0a927a`; `a1064478d4cc99c9` |
| share of demand made in the city | 0.61  | `1ed59a5c07436cf3`; `77e4b84967276e9c`; `b10a0172c749fbf0`; `2d8ba05422b44b40`; `c1090e3412edf671`; `540d8c6462db54d9`; `ceb76eb93d0a927a` |
| solar capacity against the cooling peak | 1.25 × | `7c8cc0f11d6ada25`; data/projects/design_v2.geojson; `a1064478d4cc99c9` |
| batteries | 435 MWh | `a1064478d4cc99c9` |

**A rail halt at every new quarter.** The quarters were placed on farmland next to the railways; each gets a halt on the nearest line, so the 79,837 people who move there live a short walk from a train.

| | Value | From |
|---|---:|---|
| residents with a halt in their quarter | 79,837 people | data/projects/design_v2.geojson |

14 sites in [data/projects/transport.geojson](data/projects/transport.geojson), each read with `read_sites` (`2d8ba05422b44b40`, `540d8c6462db54d9`, `8cbfe1bf69cca6bf`, `c1090e3412edf671`, `fc9d92eb44fd5d99`).

**Trees and water where the heat lands.** The 12 res-8 hexes with the most 2031 residents under the least green and canopy (greenness and land cover at 10-250 m: street heat itself is not live yet, and hot days are a 28 km grid, so they say how hot, not where). Each is planted up to 30 % canopy, with a pond or fountain square in each.

| | Value | From |
|---|---:|---|
| cooling degree days a year, 2041-2060 | 606 °C·days | `ceb76eb93d0a927a` |
| days a year above 35 °C, 2041-2060 | 10.1 days | `ceb76eb93d0a927a` |
| street trees to plant | 3,770 trees | `882c01ce9a3f0373`; `d791e9fec3e1e3cf`; `38cee1906216ec9c` |
| residents in the shaded hexes | 55,828 people | `7c8cc0f11d6ada25` |

12 sites in [data/projects/shade.geojson](data/projects/shade.geojson), each read with `read_sites` (`882c01ce9a3f0373`, `d791e9fec3e1e3cf`).

**15 shelters on safe ground, with routes out.** One per res-7 district with 1,000 or more people still in a hazard zone in 2031 (mostly homes that stay near forest): the largest existing building outside both zones on flat ground, nearest those people. Each route follows the roads and never crosses the 1-in-500 flood.

| | Value | From |
|---|---:|---|
| people still in a hazard zone in 2031 | 116,630 people | `3006536abf963ada`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| shelter places | 23,326 people | `3006536abf963ada`; `7c8cc0f11d6ada25`; data/projects/assumptions.json |
| shelter floor | 81,641 m² | `3006536abf963ada`; `7c8cc0f11d6ada25`; data/projects/assumptions.json |

30 sites in [data/projects/shelters.geojson](data/projects/shelters.geojson), each read with `read_sites` (`1f023ce8d4e1a572`, `28ac98918c5e1adb`, `3cc48ba4786d86c9`, `5ae6a1b0cc4de583`, `7e666d59e02f88f8`, `d33a89345fd014af`).
<!-- /report:smart -->

## Sustainable (15)
<!-- report:sustainable -->
Every number below comes from a receipt or from a named step in [scripts/23_projects.py](scripts/23_projects.py); assumptions are in [data/projects/assumptions.json](data/projects/assumptions.json), the full list in [PROJECTS.md](PROJECTS.md).

**Land kept green and carbon-rich.** The quarters seal only their footprint; the flood plain given back becomes wetland and the forest plots forest, so green land grows against today; the parks keep farming under the panels.

| | Value | From |
|---|---:|---|
| green land today | 15,022 ha | `a1064478d4cc99c9` |
| biomass carbon today | 574,032 t C | `a1064478d4cc99c9` |
| biomass carbon on the quarters' land today | 313 t C | `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| green land the quarters seal | 63.2 ha | `2d8ba05422b44b40`; `c1090e3412edf671`; `540d8c6462db54d9` |
| built-up land given back to green | 963 ha | `a4dabfa53c2e77d0`; `d0e3d34944c7671f`; `f259dad1712433eb`; `45073d10479867f3`; `e28f28275ab767c0` |
| green land in 2031 | 15,923 ha | `a1064478d4cc99c9`; `2d8ba05422b44b40`; `c1090e3412edf671`; `540d8c6462db54d9`; `a4dabfa53c2e77d0`; `d0e3d34944c7671f`; `f259dad1712433eb`; `45073d10479867f3`; `e28f28275ab767c0` |
| green land change | 900 ha | `a1064478d4cc99c9`; `2d8ba05422b44b40`; `c1090e3412edf671`; `540d8c6462db54d9`; `a4dabfa53c2e77d0`; `d0e3d34944c7671f`; `f259dad1712433eb`; `45073d10479867f3`; `e28f28275ab767c0` |
| biomass carbon sealed by the quarters | 60.7 t C | `7c8cc0f11d6ada25`; `2d8ba05422b44b40`; `c1090e3412edf671`; `540d8c6462db54d9` |
| biomass carbon in 2031, before regrowth | 573,972 t C | `a1064478d4cc99c9` |

5 sites in [data/projects/green.geojson](data/projects/green.geojson), each read with `read_sites` (`2d8ba05422b44b40`, `a4dabfa53c2e77d0`, `d0e3d34944c7671f`, `f259dad1712433eb`).
<!-- /report:sustainable -->

## Flair (40)
What we added beyond the minimum, all of it in the twin, not only in the film:

- **A twin you can break.** 53,634 buildings on the LGB's 1 m laser terrain, the worst cases switched on one by one or together: the river rises through 1-in-10, 1-in-100 and 1-in-500 years as a flowing fluid on H3 hexes; fire spreads through the WUI fuel; heat builds where nothing shades. Click any building for its residents and every PangeAI value at its spot, each with its receipt. While a flood or fire runs, the readout counts the damage live: buildings under water by depth, people, euros of damage on JRC's depth-damage curve, buildings in the fire and people moved out, with today's city struck through beside the redesign's.
- **Today ↔ 2031.** One switch plays the redesign: homes on the flood plain and among the forest sink, 14 new quarters rise on safe farmland at a rail line, the vacated flood plain turns to wetland and the forest plots to forest. Every hazard then re-plays on the new city, with the counts before and after.
- **Streets into canals.** A slider turns every street wider than X m into a canal, carved into the terrain grid itself, so the flood fluid finds it and the twin shows how much water the canals hold and how much flooded land they save (−10% of the 1-in-10 flood for every street ≥ 3 m, 5 m deep). The judged counts stay JRC's fixed zones; the canals are our case for drainage, with the numbers (see [Canals](#canals)).
- **Smart systems drawn where they go.** Solar roofs, agrivoltaic parks, wind turbines, rail halts, shade hexes and shelters with their routes are layers in the twin ([data/projects/](data/projects/)), each placed by a script from PangeAI data and read back with `read_sites`.
- **Satellite view.** DOP20 aerial photos at up to 0.3 m a pixel, fetched live near the camera, under the buildings; a bonus model that reads Sentinel-2 on its own.
- **Every PangeAI layer on the ground.** Sentinel-2 2025 and 2021, 10 m land cover, the model's finds over the hazard zones, and 21 more PangeAI grids (people, buildings, land, energy, climate, hazards) draped on the terrain under the 3D city, each with its legend and receipts (see [PangeAI layers](#pangeai-layers)).
- **Proof built in.** `./cli.sh validate` re-checks the whole submission against the brief; `./cli.sh replay` re-runs every logged call and requires the same `call_id` back.

## Bonus model
<!-- report:bonus -->
[model/train.py](model/train.py) finds built-up land in Potsdam's hazard zones from one Sentinel-2 image alone: the least cloudy scene of summer 2025 from `find_scenes` (receipt `6c597a14529ecf56`, 2025-07-01, 10 m true colour).

- **Teacher:** ESA WorldCover 2021 shares in PangeAI land_cover (receipt 38180474ecad2fd5), cells >= 90% one class. Only the labels teach; the model sees pixels and their neighbourhood (colour, brightness, greenness, texture) and nothing else.
- **Model:** a random forest on 160,000 pixels. On 1 km blocks it never saw: **94%** of 200,000 pixels right; built-up recall 96%, water 96%, trees 94%.
- **Finds:** [model/finds.geojson](model/finds.geojson), **1,127** patches of built-up land (p ≥ 0.8, ≥ 0.25 ha, cut to 200 m squares) inside a hazard zone: 1126 in the wildfire zone, 202 in the river flood zone. Each carries its confidence and zones.
- **Checked against data the model never saw:** 1,084 of 1,127 finds (96.2%) hold an Overture building footprint; 1,123 (99.6%) hold a building or GHSL built surface. The rest are paved yards and car parks, which are built-up too.

![Sentinel-2, 2025-07-01, with the finds in red](model/finds.jpg)

Run it: `./cli.sh model` (needs `./cli.sh venv`).
<!-- /report:bonus -->

## Where the data runs out
- **Coastal flood:** `check_city` gives no number for Potsdam (inland); not scored.
- **Soil carbon** is not served yet (`soil_carbon` pending in `list_layers`, receipt `e4ed8844b6adfe00`), so Sustainable counts above-ground biomass carbon only, and biomass is the 2010 map.
- **Heat** has no street-level layer yet (`street_heat` pending): the shade project ranks hexes by greenness and canopy height instead, and `hot_days` is a 28 km climate cell (10 days a year over 35 °C in 2041–2060, under the 30-day rule), so heat is not a scored zone.
- **Flood zones are static** (JRC, 1-in-500 depth): canals and defences cannot change the judged counts; our fluid simulation and its numbers are our own case, not PangeAI's.
- **Wildfire** is a class map (WUI 2020 + burns 2017–24), not fire behaviour: 59% of the city's area and 99% of its people are in it, so a plan can lower it only by moving people, not by firebreaks.
- **Residents in the twin** are our estimate per building (GHSL 2025 shared by floor area); they land within 3% of `check_city` on the flood and 0.1% on wildfire. The judged numbers are PangeAI's, not ours.
- **Bonus model labels** are WorldCover 2021 at 50 m, so the model learns 50 m-pure classes; a patch it calls built-up can be a car park or a yard as well as a roof.

## Run the twin

### One command
```sh
./cli.sh            # serve the committed build on http://localhost:8124/ and open it
./cli.sh api        # same, with the Rust API server (/api/v1, marks)
./cli.sh build      # rebuild all Potsdam data, then serve
./cli.sh hazards    # rebuild only the hazard layers, then serve
./cli.sh test       # Rust tests + headless-Chrome check

./cli.sh venv       # Python packages for the data scripts and the model (.venv, uv)
./cli.sh login      # sign in to PangeAI once
./cli.sh design     # the 2031 design from the PangeAI exports (no calls)
./cli.sh judge      # save_shapes + read_sites over the design (--from-log: no calls)
./cli.sh projects   # power, transport, shade, shelters, green
./cli.sh model      # bonus model on Sentinel-2
./cli.sh sentinel   # pull a Sentinel-2 scene (find_scenes, logged): --year 2023, --start/--end, --list
./cli.sh twinlayers # rebuild the twin's Sentinel-2, land cover, model and PangeAI grid layers (no calls)
./cli.sh report     # README results from the verified receipts (--check)
./cli.sh validate   # the whole submission against the brief
./cli.sh replay     # re-run every logged call: the same call_id must come back
./cli.sh receipts   # log/RECEIPTS.md, every ID in the order the work used them
./cli.sh film       # the one-minute film into film/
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

### PangeAI layers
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

**◎ Finds** opens the bonus model's panel and draws its finds on the map, over any basemap, coloured by confidence:
- **Scorecard:** how many finds, how many an Overture building or GHSL built-up surface confirms, finds per hazard zone, and the held-out precision and recall per class. All of it updates as the **confidence slider** moves, and the map redraws with it.
- **Click a find**, where no building is, for its card: class, confidence, area, zones, what Overture and GHSL say there, and its receipts. Finds no independent data confirms are flagged. "See it" switches between the model's view (Sentinel-2) and the truth (aerial photo); the find stays outlined in yellow.
- **Judge 10** flies to ten random finds in turn, the way the judges check them; **The report's 10** replays the sample in `model/report.json`.

`model/twin_finds.py` (run by `./cli.sh twinlayers`) writes the shapes and cards: `twin/web/data/potsdam/model/finds.bin` and `twin/web/data/potsdam/model/finds.json`. `?finds` opens the panel from the URL.

To add another Sentinel-2 scene:
```sh
./cli.sh sentinel --year 2023                          # least cloudy scene of summer 2023
./cli.sh sentinel --start 2024-03-01 --end 2024-04-30  # any period up to 10 years
./cli.sh sentinel --list                               # the scenes pulled so far
```
`model/sentinel.py` asks `find_scenes` through `scripts/pangeai.py`, so the call and its receipt are logged. A period already asked for is not asked again. It saves the scene clipped to the city as `data/raw/scenes/<key>_<date>.tif` (10 m, UTM, the receipt in its tags), lists it in `model/scenes.json` and rebuilds the layers, so the twin gets a "Sentinel-2 <year>" button.

### Use the simulator
The **Hazards** tab opens on the simulator:
- **Scenarios:** river flood at 1-in-10, 1-in-100 and 1-in-500 years (the worst case), wildfire, and summer heat. Switch any of them on or off; **All on** / **All off** switch everything. With several on, a building takes the colour of the first one that reaches it (floods first, then heat, then wildfire).
- **Count hazards per building:** colours each building by how many of the three hazards reach it.
- **Impact:** what the scenarios that are on reach together: buildings, estimated residents, floor area, substations, the power plant, and km of power lines, railways and waterways. Under it are the judged resident counts from `check_city` (receipt `a1064478d4cc99c9`).
- **Live damage** (`twin/web/damage.js`), under the readout while a simulation runs. Each building knows the H3 hex it stands on (the `hex` column of `hazards.bin`), and the flood fluid and the fire post their state per hex a few times a second:
  - **River flood:** buildings under water now, split by depth (under 0.5 m, 0.5–1.5 m, deeper), the people in them and the peak, and the damage so far. Damage follows the deepest water each building has had, on JRC's European depth-damage curve for homes (Huizinga et al. 2017), times the building's footprint times €700/m² for structure and contents (our estimate). Only the flood's own land counts, as in the scored zone. With canals on, the same flood without canals is counted too, and the readout shows what the canals save.
  - **Wildfire:** buildings in the fire now, buildings reached, people moved out, and the value in the fire's path (floor area × €2,000/m² to rebuild, our estimate). The fire map says where fire can reach, not what burns down, so this is the value at stake, not a loss.
  - **In Redesign 2031,** the same water and fire are also counted on today's city, shown struck through. For the 1-in-500 flood: 13 people under water instead of 30,273 at the peak, and €44k of damage instead of about €290–340 m.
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
| `data/raw/grids/` | PangeAI rasters at 50 m: hazards, land cover, people and land, energy and climate, building height; `10m/`: land cover at 10 m in 12 boxes |
| `data/raw/scenes/` | Sentinel-2 scenes from `find_scenes`, clipped to the city (`./cli.sh sentinel`) |
| `data/raw/features/` | PangeAI features: buildings, roads, substations, power lines, power plants, railways, waterways, protected areas |
| `data/derived/` | Our own computed data (made by `scripts/`) |
| `data/projects/` | The 2031 design, its judged totals and every project with its numbers and receipts |
| `log/RECEIPTS.md` | Every PangeAI ID, step by step, with links to its reply and re-run |
| `log/calls.jsonl` | Every tool call with its `call_id` |
| `scripts/` | PangeAI client, design, judge, projects, report and validation, numbered in run order |
| `twin/` | The 3D digital twin (static site) |
| `model/` | Bonus satellite model, the Sentinel-2 puller (`sentinel.py`) and the twin's layers (`twin_layers.py`) |
| `film/` | One-minute film |
