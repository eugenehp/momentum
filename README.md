# Utopia vs the Earth: Potsdam

*Build Hard or Die Trying* hackathon, TUM.ai Summit. **Team Ambrosia.** PangeAI organization: **porefi's Organization** (`xs7qGyuoFBWAOuFuKx6U92P1jdriWhNS`), where every call below was made.

- **Plan for re-scoring:** shapes ref `9580d5520d8e91c5` (saved with `save_shapes`, receipts `091900bc4544ae8f`, `bac1de4b53173880`, `4af3a4ab440db485`), GeoJSON [data/projects/design_v2.geojson](data/projects/design_v2.geojson) (see [Hazard-proof](#hazard-proof-30))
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
**Plan for re-scoring:** shapes ref **`9580d5520d8e91c5`**, saved with `save_shapes` in 3 appended batches (receipts `091900bc4544ae8f`, `bac1de4b53173880`, `4af3a4ab440db485`). GeoJSON: [data/projects/design_v2.geojson](data/projects/design_v2.geojson). It is the whole city: 15 new quarter parts, 124 staying city parts, each with `residents` and `built_m2` (building footprint, the GHSL measure). Residents placed: 203,777 of 203,777, so everyone stays. Emptied land is left out.

Judged with `read_sites` at the worst-case layers (17 pages, receipts in [data/projects/design.json](data/projects/design.json), first `1ebd7452ffe51ca2`); today from `check_city` (`a1064478d4cc99c9`).

| Hazard | Residents in zone today | In the plan | Footprint in zone today | In the plan |
|---|---:|---:|---:|---:|
| River flood, 1-in-500 | 32,484 | **0** (−100%) | 2,121,424 m² | **2 m²** (−99.9999%) |
| Wildfire (WUI 2020 + 2017–24 burns) | 201,632 | **57,398** (−71.5%) | 11,499,881 m² | **2,282,142 m²** (−80.2%) |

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

**Solar roofs on the 15 new quarters.** Every roof of the new quarters carries panels; the quarters sit on farmland where the solar atlas gives 2.99 kWh/kWp a day.

| | Value | From |
|---|---:|---|
| roof area of the quarters | 1,158,788 m² | data/projects/design_v2.geojson |
| panels | 139 MWp | data/projects/design_v2.geojson |
| power a year | 152 GWh | `c3007f2b3c1985a3`; `0c7ce5b0110ba4ef`; the 1 site reads below |

15 sites in [data/projects/power.geojson](data/projects/power.geojson), each read with `read_sites` (`023fd45efee0ae3f`).

**Solar on 30 % of today's roofs.** Retrofit on the city that stays: today's built surface from GHSL.

| | Value | From |
|---|---:|---|
| built surface of the staying city | 381,553 m² | `7c8cc0f11d6ada25` |
| panels | 13.7 MWp | `7c8cc0f11d6ada25` |
| power a year | 14.8 GWh | `7c8cc0f11d6ada25`; `8226f15d36a4e2ca` |

**Agrivoltaic parks on the sunniest safe farmland.** Res-9 hexes (10.5 ha) that are at least 80 % cropland, outside both hazard zones and protected areas, ranked by the solar atlas; panels stand on stilts, so the land stays farmed and green.

| | Value | From |
|---|---:|---|
| panels | 18.7 MWp | `7f8edea961f900af`; the 2 site reads below |
| power a year | 20.4 GWh | `7f8edea961f900af`; the 2 site reads below |

5 sites in [data/projects/power.geojson](data/projects/power.geojson), each read with `read_sites` (`6414fa4f415830cc`, `847fc79718b9e714`).

**4 wind turbines where the wind atlas is strongest.** Cells with the most wind power at 100 m that are at least 1 km from every 2031 home, outside protected areas, water and the flood.

| | Value | From |
|---|---:|---|
| turbines | 20 MW | data/projects/assumptions.json |
| power a year | 62.3 GWh | `6414fa4f415830cc`; the 2 site reads below |

4 sites in [data/projects/power.geojson](data/projects/power.geojson), each read with `read_sites` (`7f8edea961f900af`, `847fc79718b9e714`).

**The balance, and storage for the hot evenings.** Local supply against the year's demand; solar meets the cooling peak in the afternoon, the batteries carry it after sunset, and the grid links take the rest.

| | Value | From |
|---|---:|---|
| local supply a year | 249 GWh | `6414fa4f415830cc`; `847fc79718b9e714`; `7f8edea961f900af`; `023fd45efee0ae3f`; `c3007f2b3c1985a3`; `0c7ce5b0110ba4ef` |
| demand a year | 345 GWh | `ceb76eb93d0a927a`; `a1064478d4cc99c9` |
| share of demand made in the city | 0.72  | `6414fa4f415830cc`; `847fc79718b9e714`; `7f8edea961f900af`; `023fd45efee0ae3f`; `c3007f2b3c1985a3`; `0c7ce5b0110ba4ef`; `ceb76eb93d0a927a` |
| solar capacity against the cooling peak | 1.58 × | `7c8cc0f11d6ada25`; `a1064478d4cc99c9`; data/projects/design_v2.geojson |
| batteries | 435 MWh | `a1064478d4cc99c9` |

**A rail halt at every new quarter.** The quarters were placed on farmland next to the railways; each gets a halt on the nearest line, so the 144,849 people who move there live a short walk from a train.

| | Value | From |
|---|---:|---|
| residents with a halt in their quarter | 144,849 people | data/projects/design_v2.geojson |

15 sites in [data/projects/transport.geojson](data/projects/transport.geojson), each read with `read_sites` (`023fd45efee0ae3f`, `0c7ce5b0110ba4ef`, `af9ea474c4c77a81`, `c3007f2b3c1985a3`, `e594586aa675023a`).

**Trees and water where the heat lands.** The 12 res-8 hexes with the most 2031 residents under the least green and canopy (greenness and land cover at 10-250 m: street heat itself is not live yet, and hot days are a 28 km grid, so they say how hot, not where). Each is planted up to 30 % canopy, with a pond or fountain square in each.

| | Value | From |
|---|---:|---|
| cooling degree days a year, 2041-2060 | 606 °C·days | `ceb76eb93d0a927a` |
| days a year above 35 °C, 2041-2060 | 10.1 days | `ceb76eb93d0a927a` |
| street trees to plant | 4,099 trees | `6a3c9617fb2cf2fb`; the 2 site reads below |
| residents in the shaded hexes | 44,184 people | `7c8cc0f11d6ada25` |

12 sites in [data/projects/shade.geojson](data/projects/shade.geojson), each read with `read_sites` (`9a909856f5e0324d`, `afced62863442baf`).

**5 shelters on safe ground, with routes out.** One per res-7 district with 1,000 or more people still in a hazard zone in 2031 (mostly homes that stay near forest): the largest existing building outside both zones on flat ground, nearest those people. Each route follows the roads and never crosses the 1-in-500 flood.

| | Value | From |
|---|---:|---|
| people still in a hazard zone in 2031 | 54,861 people | `3006536abf963ada`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| shelter places | 10,972 people | `3006536abf963ada`; `7c8cc0f11d6ada25`; data/projects/assumptions.json |
| shelter floor | 38,403 m² | `3006536abf963ada`; `7c8cc0f11d6ada25`; data/projects/assumptions.json |

10 sites in [data/projects/shelters.geojson](data/projects/shelters.geojson), each read with `read_sites` (`1a359c0a28261651`, `b3b057eeaf7f1c81`).
<!-- /report:smart -->

### Resilience: the grid and the railway above the flood, and the warning
The design moves people out of harm's way; the substations, railway and power lines stay where they are. As the organizers suggested, each is raised above PangeAI's worst-case water at its spot plus freeboard, each depth read with `read_sites` ([scripts/25_resilience.py](scripts/25_resilience.py), sites in [data/projects/resilience.geojson](data/projects/resilience.geojson)).

<!-- report:resilience -->
Every number below comes from a receipt or from a named step in [scripts/25_resilience.py](scripts/25_resilience.py) and [scripts/26_sprinklers.py](scripts/26_sprinklers.py); assumptions are in [data/projects/resilience_assumptions.json](data/projects/resilience_assumptions.json) and [data/projects/sprinklers_assumptions.json](data/projects/sprinklers_assumptions.json), the full list in [PROJECTS.md](PROJECTS.md).

**10 drainage pumping stations at the flood's edge.** Where the 1-in-500 flood borders what stays in 2031 (homes, the new quarters, substations), each station stands on dry ground next to it and lifts the water the flood leaves behind, in hollows and behind the canals' flood gates, back into the river: its catchment's share of the 1-in-100 flood in 48 hours. Pumps cannot hold a river back at its peak, so they do not change who is in the zone; they shorten how long streets, cellars and substations stand in water.

| | Value | From |
|---|---:|---|
| pumping capacity | 50.9 m³/s | `3006536abf963ada`; data/projects/assumptions.json |
| pump power | 3.52 MW | `3006536abf963ada`; data/projects/assumptions.json |
| pump power against the city's solar capacity | 0.021  | `3006536abf963ada`; `8226f15d36a4e2ca` |

10 sites in [data/projects/resilience.geojson](data/projects/resilience.geojson), each read with `read_sites` (`091268c256260e0c`, `992cd2c940cac432`, `d8d35c4920075b66`, `dc0169e5d36f6a05`).

**95 substations raised above the worst-case flood.** The design moves people out of the flood, not the grid. Each substation the 1-in-500 flood reaches is raised on a plinth taller than PangeAI's worst-case depth at its spot plus 0.5 m freeboard, so the power stays on for the people around it.

| | Value | From |
|---|---:|---|
| substations in the worst-case flood zone | 101 substations | `655b43f5b4f678ce`; `3006536abf963ada` |
| of them with water at their spot in read_sites | 95 substations | the 13 site reads below |
| deepest water at a substation | 5 m | the 13 site reads below |
| highest plinth | 5.50 m | the 13 site reads below |
| mean plinth | 1.90 m | the 13 site reads below |

95 sites in [data/projects/resilience.geojson](data/projects/resilience.geojson), each read with `read_sites` (`1f7cc6737fc0ca86`, `2890ce30391af03d`, `38f09f131fa6399c`, `55e389b262f321f9`, `66c6c4f7507b148e`, `aad463c96bbe3519`, `bb3a02ae26b5c8f0`, `bc712b555c68398b`, `db9a943cfae03eee`, `f0d0fe9bf265cb8c`, `f3d9aa2068ce9077`, `f8a9ae1a2db189e9`, `f93b4afc48a205ba`).

**71.9 km of railway on embankments above the flood.** Track the worst-case flood reaches is lifted on embankments (or its existing ones raised) to the deepest water along each section plus 0.5 m, so the halts at the new quarters stay reachable in the flood.

| | Value | From |
|---|---:|---|
| railway sections with water along them | 160 sections | the 17 site reads below |
| length in the flood zone | 71.9 km | `885546ad4f9a7c0a`; the 17 site reads below |
| highest raise | 6 m | the 17 site reads below |

160 sites in [data/projects/resilience.geojson](data/projects/resilience.geojson), each read with `read_sites` (`021d42f64f0ada3d`, `0c8df314e52c544e`, `200078276311e5ee`, `430b5f607bdaec6f`, `46f239e5b81e277b`, `5da222b47938f57b`, `634d82c19c393d93`, `7eb474ab36b66513`, `80def63ffc677822`, `87c42219ccd1f4a4`, `aa85b4fc8dcaaeb9`, `cbc14f73a2e577bd`, `d0f12e989f434e87`, `d6224b838eb76047`, `e19d953ae6872671`, `ede96bf9edacf89c`, `f06ae937a1dce45d`).

**Pylon footings on 57 power-line sections above the flood.** Overhead lines hang far above any flood; their pylons stand in it. Each footing in the worst-case flood is raised to the deepest water along its section plus 0.5 m.

| | Value | From |
|---|---:|---|
| power line sections with water along them | 57 sections | the 6 site reads below |
| length in the flood zone | 31.8 km | `107352c4b77c0dd6`; the 6 site reads below |
| highest raise | 6.10 m | the 6 site reads below |

57 sites in [data/projects/resilience.geojson](data/projects/resilience.geojson), each read with `read_sites` (`1282b8fea18bc0d0`, `65f4278e473e1c61`, `731edca955508180`, `79197d5147664e37`, `e2cd0edae0c32852`, `e400420c1dc94ad6`).

**Defensible space round the power plant and the substations at the forest edge.** The wildfire zone stays as it is in the judges' re-run, so the grid is made to survive a fire instead: 30 m of cleared, non-flammable ground (gravel, mown grass, no stored fuel) round each substation and the HKW Potsdam-Süd plant in the zone. That is far less clearing than a firebreak through the forest, which would cost green land and biodiversity.

| | Value | From |
|---|---:|---|
| substations in the wildfire zone | 497 substations | `655b43f5b4f678ce`; `3006536abf963ada` |
| ground kept clear round them and the plant | 141 ha | `655b43f5b4f678ce`; `4931421354de0439` |

1 sites in [data/projects/resilience.geojson](data/projects/resilience.geojson), each read with `read_sites` (`6a54aa7358a03e54`).

**Warning and evacuation: who leaves when, and where to.** A river flood on the Havel is forecast days ahead: at a 48 h warning the last homes near the flood and the raised substations are checked, and anyone in a hex the water may reach leaves by rail from the halts at the new quarters. A forest fire gives about 1 h: the districts at the forest edge go to their shelter along the routes out by bus and car (at most 35 min at 15 km/h, inside the warning); on foot it would take up to 146 min, so walking is only for the nearest streets. A fire reaches a few districts at a time, not the whole zone, so the shelters keep places for a share of the people at risk; the others go to family, friends or hotels outside the zone.

| | Value | From |
|---|---:|---|
| warning before the worst flood peaks | 48 h | data/projects/resilience.json assumptions |
| warning before a forest fire reaches homes | 1 h | data/projects/resilience.json assumptions |
| shelters | 5 shelters | data/projects/shelters.geojson |
| longest drive to a shelter | 35.1 min | data/projects/shelters.geojson |
| mean drive to a shelter | 20.5 min | data/projects/shelters.geojson |
| longest walk to a shelter | 146 min | data/projects/shelters.geojson |
| mean walk to a shelter | 85.3 min | data/projects/shelters.geojson |
| people the shelters' districts hold | 54,860 people | data/projects/shelters.geojson |
| people still in a hazard zone in 2031 | 54,861 people | data/projects/projects.json |
| shelter places | 10,972 people | data/projects/projects.json |
| share of them a shelter place is kept for | 20 % | data/projects/projects.json |

5 sites in [data/projects/shelters.geojson](data/projects/shelters.geojson).

**39 km of wildfire sprinklers along the forest edge.** The plan still leaves people in the wildfire zone, and the judges' re-run keeps that zone fixed, so the homes at the forest edge are made to survive a fire instead. A sprinkler line runs along every stretch where 2031 homes in the zone meet forest or shrubland: heads every 15 m wet the gardens, roofs and the edge of the trees through the front and the ember shower after it, which is when most houses catch. Each stretch has a pump at the nearest open water (Potsdam's lakes and the Havel) and a battery charged by the city's solar, so it runs for 6 h when the grid fails. No forest is cleared, unlike a firebreak, so green land and biodiversity are kept. It does not stop a crown fire in the forest itself; it keeps sparks from turning into house fires. The largest system, sprinkler-06, covers about 15,629 people.

| | Value | From |
|---|---:|---|
| people living in the wildfire zone in 2031 (this grid) | 58,244 people | `3006536abf963ada`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| of them within ember_m of the forest, covered by a line | 46,639 people | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| line hexes read | 182 hexes | `00c1a5b308c45907`; `03dc16ae29c0edc4`; `0b7115a5061c8573`; `122a73ff493067a6`; `21d3e16afac0da86`; `2322993b43a2d6ea`; `26808f3f4b0b9b65`; `43c7dffb81992298`; `66770bdc313d070e`; `696d38d7350d09ec`; `6eea8137cbf1f671`; `74fcc20f238205fc`; `7505cf9a67f075dd`; `7e47a0bf520cc4be`; `7f27f9becd277a87`; `8dabbb9a11c3fda7`; `948331f7fb93a321`; `9e7e8e2129cfeb2c`; `a6103b477cda9842`; `b0b20442245abff4`; `b2d0729b2029e399`; `c8e978eeb3aa8e24`; `d19c86443a3297d2`; `e12ee37d55618aa5`; `ecb35ce28365b4ec`; `f1b11149ecda51b5`; `f44f03327393cf1c`; the 1 site reads below |
| of them in the wildfire zone in read_sites | 182 hexes | `00c1a5b308c45907`; `03dc16ae29c0edc4`; `0b7115a5061c8573`; `122a73ff493067a6`; `21d3e16afac0da86`; `2322993b43a2d6ea`; `26808f3f4b0b9b65`; `43c7dffb81992298`; `66770bdc313d070e`; `696d38d7350d09ec`; `6eea8137cbf1f671`; `74fcc20f238205fc`; `7505cf9a67f075dd`; `7e47a0bf520cc4be`; `7f27f9becd277a87`; `8dabbb9a11c3fda7`; `948331f7fb93a321`; `9e7e8e2129cfeb2c`; `a6103b477cda9842`; `b0b20442245abff4`; `b2d0729b2029e399`; `c8e978eeb3aa8e24`; `d19c86443a3297d2`; `e12ee37d55618aa5`; `ecb35ce28365b4ec`; `f1b11149ecda51b5`; `f44f03327393cf1c`; the 1 site reads below |
| sprinkler systems | 33 systems | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| length of sprinkler line | 39.0 km | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| sprinkler heads | 2,617 heads | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| water flow, all systems at once | 785 L/s | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| water for one full run, all systems | 16,958 m³ | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| pump power, all systems | 503 kW | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| battery for one full run, all systems | 3.77 MWh | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| longest main from the water to its line | 1.49 km | `3006536abf963ada`; `38180474ecad2fd5`; `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| highest lift from the intake to the line | 33.8 m | `7c8cc0f11d6ada25` |
| forest cleared for it | 0 ha | `38180474ecad2fd5`; data/derived/design_v2_cells.bin |

215 sites in [data/projects/sprinklers.geojson](data/projects/sprinklers.geojson), each read with `read_sites` (`1245c34a583af21b`, `1298335434490ca5`, `1e8b8b3dee6d8b40`, `5033cc04dd41dd88`, `609c6720f606aca7`, `beb9a43f86a59781`).
<!-- /report:resilience -->

## Sustainable (15)
<!-- report:sustainable -->
Every number below comes from a receipt or from a named step in [scripts/23_projects.py](scripts/23_projects.py); assumptions are in [data/projects/assumptions.json](data/projects/assumptions.json), the full list in [PROJECTS.md](PROJECTS.md).

**Land kept green and carbon-rich.** The quarters seal only their footprint; the flood plain given back becomes wetland and the forest plots forest, so green land grows against today; the parks keep farming under the panels.

| | Value | From |
|---|---:|---|
| green land today | 15,022 ha | `a1064478d4cc99c9` |
| biomass carbon today | 574,032 t C | `a1064478d4cc99c9` |
| biomass carbon on the quarters' land today | 442 t C | `7c8cc0f11d6ada25`; data/derived/design_v2_cells.bin |
| green land the quarters seal | 115 ha | `c3007f2b3c1985a3`; `0c7ce5b0110ba4ef`; the 1 site reads below |
| built-up land given back to green | 1,586 ha | `ad7d7347e3c8df86`; `a48aaf4a998204b4`; `433af18a603cca09`; the 3 site reads below |
| green land in 2031 | 16,494 ha | `a1064478d4cc99c9`; `c3007f2b3c1985a3`; `0c7ce5b0110ba4ef`; `ad7d7347e3c8df86`; `a48aaf4a998204b4`; `433af18a603cca09`; the 4 site reads below |
| green land change | 1,471 ha | `a1064478d4cc99c9`; `c3007f2b3c1985a3`; `0c7ce5b0110ba4ef`; `ad7d7347e3c8df86`; `a48aaf4a998204b4`; `433af18a603cca09`; the 4 site reads below |
| biomass carbon sealed by the quarters | 119 t C | `7c8cc0f11d6ada25`; `c3007f2b3c1985a3`; `0c7ce5b0110ba4ef`; the 1 site reads below |
| biomass carbon in 2031, before regrowth | 573,913 t C | `a1064478d4cc99c9` |

6 sites in [data/projects/green.geojson](data/projects/green.geojson), each read with `read_sites` (`023fd45efee0ae3f`, `a4dabfa53c2e77d0`, `d0e3d34944c7671f`, `f259dad1712433eb`).
<!-- /report:sustainable -->

## Flair (40)
What we added beyond the minimum, all of it in the twin, not only in the film:

- **A twin you can break.** 53,634 buildings on the LGB's 1 m laser terrain, the worst cases switched on one by one or together: the river rises through 1-in-10, 1-in-100 and 1-in-500 years as a flowing fluid on H3 hexes; fire spreads through the WUI fuel; heat builds where nothing shades. Click any building for its residents and every PangeAI value at its spot, each with its receipt. While a flood or fire runs, the readout counts the damage live: buildings under water by depth, people, euros of damage on JRC's depth-damage curve, buildings in the fire and people moved out, with today's city struck through beside the redesign's.
- **Today ↔ 2031.** One switch plays the redesign: homes on the flood plain and among the forest sink, the new quarters rise on safe farmland at a rail line, the vacated flood plain turns to wetland and the forest plots to forest. Every hazard then re-plays on the new city, with the counts before and after.
- **Streets into canals.** A slider turns every street wider than X m into a canal, carved into the terrain grid itself, so the flood fluid finds it and the twin shows how much water the canals hold and how much flooded land they save (−10% of the 1-in-10 flood for every street ≥ 3 m, 5 m deep). The judged counts stay JRC's fixed zones; the canals are our case for drainage, with the numbers (see [Canals](#canals)).
- **Smart systems drawn where they go.** Solar roofs, agrivoltaic parks, wind turbines, rail halts, shade hexes and shelters with their routes are layers in the twin ([data/projects/](data/projects/)), each placed by a script from PangeAI data and read back with `read_sites`.
- **The change, drawn on the map** (`twin/web/overlay.js`). In Redesign 2031, arcs carry the people who move from the flood plain and the forest edge to the new quarters (illustrative: each district goes to the nearest quarter with room). With a flood on, the 95 substations it reaches show red today and green, labelled with their plinth, in 2031, and the railway raised on embankments shows as green lines (`scripts/25_resilience.py`).
- **A scorecard with receipts** (`twin/web/scorecard.js`, data written by `./cli.sh report`): today → 2031 for each judged category, each number with chips that open its PangeAI receipt.
- **Satellite view.** DOP20 aerial photos at up to 0.3 m a pixel, fetched live near the camera, under the buildings; a bonus model that reads Sentinel-2 on its own.
- **Every PangeAI layer on the ground.** Sentinel-2 2025 and 2021, 10 m land cover, the model's finds over the hazard zones, and 21 more PangeAI grids (people, buildings, land, energy, climate, hazards) draped on the terrain under the 3D city, each with its legend and receipts (see [PangeAI layers](#pangeai-layers)).
- **Proof built in.** `./cli.sh validate` re-checks the whole submission against the brief; `./cli.sh replay` re-runs every logged call and requires the same `call_id` back.

## Bonus model
<!-- report:bonus -->
Models that read imagery alone, code in [model/aerial.py](model/aerial.py), [model/sentinel.py](model/sentinel.py), [model/train.py](model/train.py), [model/train_rlx.py](model/train_rlx.py), [model/twin_finds.py](model/twin_finds.py), [model/twin_layers.py](model/twin_layers.py). The judges draw 10 finds at random; ten drawn the same way, with our own check of each, are in [model/report.json](model/report.json).

**Sentinel-2, 10 m: rlx U-Net (118,807 weights), 2500 steps on metal**. Images from `find_scenes`: `6c597a14529ecf56`, `b0e5af4ee0ff9711` (main scene 2025-07-01).

- **Teacher:** PangeAI building footprints (receipt 0bbec20fe355bb6d) and ESA WorldCover 2021 at 10 m in PangeAI land_cover (12 export_grid boxes, ece0443d8bdfb412 ... 1608e6ea18d25b2f). The model sees only the image's pixels.
- **Held out** (areas it never trained on): **85%** of 744,354 pixels right, on 2,966,439 training pixels.

| Class | Precision | Recall | Test pixels |
|---|---:|---:|---:|
| water | 94% | 98% | 67,707 |
| building | 47% | 38% | 20,458 |
| liveable | 57% | 73% | 47,067 |
| building site | 26% | 50% | 1,162 |
| trees | 95% | 89% | 366,564 |
| grass and parks | 75% | 82% | 147,029 |
| cropland | 82% | 80% | 94,367 |

- **Finds:** [model/finds.geojson](model/finds.geojson), **1,484** inside a hazard zone (68 building, 71 liveable, 6 building site, 1,339 park); 1,476 in the wildfire zone, 298 in the river flood zone. Each find lists the H3 hexagons it covers.
- **Checked against data the model never saw:** 1,479 of 1,484 finds (99.7%) hold up, by class: a building needs an Overture footprint, liveable land a footprint or GHSL built surface, a park greenness (NDVI) of 0.4 or more or trees of 3 m or more, a building site NDVI under 0.4.

**Aerial photos, high resolution: rlx U-Net (118,375 weights), 3000 steps on metal**, 2 m pixels. Input: aerial photos DOP20c (© GeoBasis-DE/LGB, dl-de/by-2-0) at 2 m, model/aerial.py; cut to the box of the Sentinel-2 scene `6c597a14529ecf56`, `b0e5af4ee0ff9711` (`find_scenes`).

- **Teacher:** PangeAI building footprints (receipt 0bbec20fe355bb6d) and ESA WorldCover 2021 at 10 m in PangeAI land_cover (12 export_grid boxes, ece0443d8bdfb412 ... 1608e6ea18d25b2f). The model sees only the image's pixels.
- **Held out** (areas it never trained on): **83%** of 18,608,850 pixels right, on 74,160,975 training pixels.

| Class | Precision | Recall | Test pixels |
|---|---:|---:|---:|
| water | 94% | 98% | 1,692,675 |
| building | 46% | 46% | 427,011 |
| liveable | 55% | 71% | 1,305,591 |
| building site | 27% | 37% | 28,952 |
| trees | 94% | 86% | 9,123,950 |
| grass and parks | 73% | 78% | 3,671,654 |
| cropland | 80% | 81% | 2,359,017 |

- **Finds:** [model/finds_hr.geojson](model/finds_hr.geojson), **1,832** inside a hazard zone (83 building, 29 liveable, 0 building site, 1,720 park); 1,821 in the wildfire zone, 400 in the river flood zone. Each find lists the H3 hexagons it covers.
- **Checked against data the model never saw:** 1,831 of 1,832 finds (99.9%) hold up, by class: a building needs an Overture footprint, liveable land a footprint or GHSL built surface, a park greenness (NDVI) of 0.4 or more or trees of 3 m or more, a building site NDVI under 0.4.

![The finds over the Sentinel-2 image, by class](model/finds.jpg)

![The high-resolution finds over the aerial photos, by class](model/finds_hr.jpg)

Run it: `./cli.sh model`.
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

### Use the simulator
The **Hazards** tab opens on the simulator:
- **Scenarios:** river flood at 1-in-10, 1-in-100 and 1-in-500 years (the worst case), wildfire, and summer heat. Switch any of them on or off; **All on** / **All off** switch everything. With several on, a building takes the colour of the first one that reaches it (floods first, then heat, then wildfire).
- **Count hazards per building:** colours each building by how many of the three hazards reach it.
- **Impact:** what the scenarios that are on reach together: buildings, estimated residents, floor area, substations, the power plant, and km of power lines, railways and waterways. Under it are the judged resident counts from `check_city` (receipt `a1064478d4cc99c9`).
- **Live damage** (`twin/web/damage.js`), under the readout while a simulation runs. Each building knows the H3 hex it stands on (the `hex` column of `hazards.bin`), and the flood fluid and the fire post their state per hex a few times a second:
  - **River flood:** buildings under water now, split by depth (under 0.5 m, 0.5–1.5 m, deeper), the people in them and the peak, and the damage so far. Damage follows the deepest water each building has had, on JRC's European depth-damage curve for homes (Huizinga et al. 2017), times the building's footprint times €700/m² for structure and contents (our estimate). Only the flood's own land counts, as in the scored zone. With canals on, the same flood without canals is counted too, and the readout shows what the canals save.
  - **Wildfire:** buildings in the fire now, buildings reached, people moved out, and the value in the fire's path (floor area × €2,000/m² to rebuild, our estimate). The fire map says where fire can reach, not what burns down, so this is the value at stake, not a loss.
  - **In Redesign 2031,** the same water and fire are also counted on today's city, shown struck through, so the readout shows both cities under the same flood or fire as it spreads.
- **Infrastructure:** substations, power lines, the power plant, railways, waterways and protected areas, drawn on the ground. Each has its own switch.
- **Building card:** click a building for its estimated residents and every PangeAI value at its location, each with its receipt.

- **Pontoon streets:** every street at least as wide as the slider says (3–20 m, carriageway width) is a floating pontoon. Three modes:
  - **Street:** pontoons raised to street level and locked; cars drive on them.
  - **Channel:** pontoons lowered into canals 0.5–5 m deep (slider); boats float in them.
  - **Auto:** channels while a river flood, the wildfire or the hot day is on, streets otherwise.

  Flood gates where the channels meet a river (Automatic, Closed, Open); after the flood the channels drain the residual water through them. The channels are cut into the terrain grid itself, so the ground you see has them and the flood fluid finds them there. `?canals=8` starts in channel mode for streets 8 m wide or wider. More in [Pontoon streets](#pontoon-streets) and [Canals](#canals).

How the numbers are made (all in `twin/crates/pipeline/src/hazards.rs`):
- A building is in a zone when at least half of its 50 m cell is. The 1-in-100 and 1-in-10 floods count where the 1-in-500 zone holds and their own depth is over 0.
- **Residents** are estimated per building: each 50 m cell's 2025 population (GHSL) is shared among its buildings by floor area, weighted by use. People in a cell with no building go to the nearest buildings, up to 150 m away. The estimate lands within 3% of `check_city` for the worst-case flood (31,448 vs 32,484) and within 0.1% for wildfire (201,842 vs 201,632).
- **Heat** is a proxy: sealed ground × (1 − cooling from trees, water and other vegetation) over 150 m, from ESA WorldCover. Heat is not a scored zone here (10 hot days a year, under the 30-day rule).
- The pipeline writes `twin/web/data/potsdam/hazards.json` and `hazards.bin` (a per-building table), `infra_*.bin` (ground meshes) and generated layers in `twin/layers/potsdam/`. The browser computes each scenario's impact from these, so a redesigned city can be scored the same way.

### Pontoon streets
The vision: the wide streets are floating pontoons that rise and fall with the street level.
- **Normal days:** the pontoons are raised to street level and locked in place. They are ordinary streets with cars.
- **Floods:** the pontoons are lowered, and each street becomes a channel. The channels hold and carry the flood water out through the flood gates. Boats float on them, and people can swim in them.
- **Wildfire:** the pontoons are lowered too. The channels fill with water, and water sprayers along them wet the land beside them.
- **Hot days:** the open water is a surface for evaporation, which cools the streets around it.

In the twin (Hazards tab, "Pontoon streets"):
- **Modes:** Street, Channel, or Auto (lowered while a river flood, the wildfire or the hot day is on).
- **Traffic** (`twin/web/traffic.js`, in the ground worker):
  - Cars in street mode: one per 60 m of pontoon street, 30–50 km/h. Boats in channel mode: one per 140 m, 5–12 km/h.
  - All of them drive on the right of the street centrelines from `streets.bin` and turn into another pontoon street at each junction (or turn round at a dead end). Boats float on the flood water where it stands higher than the channel.
  - Vehicles are drawn only within about 1.3 camera distances of the view's centre, and not at all from more than 7 km away, where they would be under a pixel.
- **Water sprayers:**
  - When the wildfire is on in channel mode, a sprayer stands every 60 m along each channel, on alternating sides, and its jet sweeps the land beside the channel.
  - The H3 hexes the channels run through stay wet: the fire cannot spread into them, and a wet hex that is burning goes out.
  - With streets ≥ 8 m that is 1,216 sprayers and 641 wet hexes.
  - In a Node run of the fire alone (flat ground; wet hexes approximated as those the streets cross), the sprayers cut the burnt hexes from 9,010 to 6,838 and the hexes with homes the fire reaches from 6,206 to 4,124.
- **How to see it:**
  1. Open the Hazards tab.
  2. Pick a mode under "Pontoon streets".
  3. Zoom in to a few hundred metres over a wide street. (`?canals=8#1333,-70,260,40,50` starts in channel mode there.)
  4. Switch a river flood on to see the channels take the water, and the wildfire on for the sprayers.
  5. Under "Flood gates", **Fly to the gates** (then **Next gate**) takes the camera to each gate in turn. Gates exist only in channel mode, where a channel meets a river or lake: green squares while open, red while shut.

In street mode the pontoon streets are drawn as dark asphalt at street level; in channel mode as blue channels.
- **Water in the channels:**
  - In channel mode the channels are kept filled from the rivers, 1 m deep (at most 80 % of the channel depth) so the boats can float, and 90 % full in a wildfire. That water takes part in the flood simulation, so filled channels take that much less flood water.
  - The water is drawn where it really is: in the carved channel at each hex's water level, smoothed along the channel and never above the street. On the land, each flooded hex is a flat surface at its water level, and the terrain hides it wherever the ground stands higher, so the shoreline follows the terrain instead of the hex outline.
  - The channel bed is drawn grey (dry concrete) so you can see the channels fill.
  - Boats float only where the water in the channel is at least 0.4 m deep. Channels on embankments drain downhill and stay dry.
  - While no flood has run, locks hold each stretch of channel level: the pumped water runs along the channels but never out over the land. (Before, it ran downhill and piled up in the low streets: up to 1,400 ha of water on the land in a wildfire with no flood at all.) After a flood, what it leaves on the land stays as residual water.
- **Close streets merge:** where two carved streets are a single terrain cell (10 m) apart, for example the two carriageways of a dual carriageway, the cell between them is carved too, and they become one channel. With streets ≥ 8 m that adds 200 cells.
- **Not modelled yet:** the pontoons themselves (their structure and the lowering) and people swimming. The cooling from evaporation is modelled simply: see [A hot day](#a-hot-day).

### Water barriers against the wildfire
The **"Water barriers where the wildfire meets the city"** checkbox under the scenarios is off by default; `?firebarriers=1` turns it on at load.
- It lays a sprinkler line on every hex edge where the fire could jump from burnable land (fuel ≥ 0.05, the least that burns) outside the scored wildfire zone into the zone with homes. That is 2,594 edges.
- The fire cannot cross them. Switching them on or off lights the fire afresh.
- They are sprinklers, not walls: a blue pipe along each edge with a sprinkler every 8 m that sprays all the time, throwing water both ways along the line, so the strip stays soaked. The pipes are always drawn; the jets near the camera (within about 1.5 camera distances, closer than 4 km).
- Browser run (worst-case wildfire): without barriers the fire burns 9,715 hexes and reaches 6,837 hexes with homes. With them it burns 1,440 and reaches none.
- The damage readout still counts 81 buildings in the fire's path: buildings that stand outside the scored zone.
- Code: `setBarriers` in `twin/web/fire-sim.js`, `sendFireBarriers` in `twin/web/terrain-worker.js`.

### A hot day
Switching **Summer heat** on runs a hot day (`twin/web/heat-sim.js`, in the ground worker), from 06:00 to 22:00 in about a minute. In Auto mode the pontoons go down for it.
- **The air outside the city** follows a day over 35 °C: 22 °C at 05:00, 36 °C at 15:00.
- **The city:** each H3 hex is warmer than that air by up to 3 K in full sun, in proportion to the heat proxy of its buildings (footprint-weighted). Hexes without buildings are not warmer.
- **The water:** open water (the rivers and lakes, and in channel mode the channels that hold water in the flood fluid) evaporates at the Penman (1948) open-water rate: a sun term and a wind-and-dry-air term, with a 14 °C dew point and 2.5 m/s of wind. That is up to about 0.9 mm an hour in the afternoon.
- **The cooling:** the latent heat cools a hex by up to 2.5 K when all of it is water, at 500 W/m² (calibrated to the roughly 2.5 K that urban blue space is cooler than its surroundings; Völker et al. 2013). A channel covers its share of the hex and replaces the sealed street it was.
- **Spread:** each hex follows its target with a half-hour lag and exchanges heat with its neighbours, more downwind (west-southwesterly).
- **Comparison:** the same day runs with the streets as streets, so the panel can say how much cooler the channels make it.
- **On the map:** near the camera the hexes are draped on the ground in 0.5 K classes, under the parks and every street layer and cut away over the channels, so the streets and channels stay in sight. **Temperature** shows the warmth over the air outside the city (blue cooler, red warmer; within ±0.25 K nothing is drawn). **Cooling by the channels** shows only the difference the channels make. The pontoon streets, the channels and the Hybrid streets are drawn over it. Vapour puffs rise off the channel water (up to about 30 m) and drift downwind; how many and how big follows the evaporation rate. They are a picture of the rate, not a simulation of the vapour.
- **Readout:** the time, the air, the evaporation rate, the m³ (and mm) the channels gave to the air, how much cooler it is along the channels (mean and most), and how many people live where it is at least 0.5 K cooler.
- **Browser run** (streets ≥ 8 m, the Hot day film): at 15:00 the air along the channels is 0.2 K cooler on average than with streets, up to 0.6 K; by 17:30 the channels have given about 6,500 m³ of water to the air (6 mm), and over the whole day about 7,000 m³ (7.7 mm). That is modest, and the model says so: a channel 8–20 m wide covers about a tenth of a 66 m hex.
- **Not modelled:** buildings' shade, the night (heat stored in the city), and the humidity the water adds to the air.

### Films
Under **Play simulation** (which plays every scenario in turn), each hazard has its own film that starts from a clean city: **Flood defences**, **Wildfire defences** and **Hot day**. `?play=flood`, `?play=fire`, `?play=heat` (or `?play=tour`) starts one once the Hazards tab is open; add `&film` to hide the hover cards for a recording.
- **Each film** opens with a title card, then flies the camera low and flat (about 150–260 m from what it looks at, 15° over the horizon) along the defences while they rise out of the ground (the flood barriers) or start spraying (the sprinklers). Then it runs the hazard and pulls back, still low, to watch. A caption at the bottom reads the simulation live.
- **Flood defences:** the pontoons go down into channels; the camera starts at the flood gate nearest the old town (a wall across the channel), then glides along the bank barriers (2 m crest) as they rise. Then the 1-in-500 flood runs against them, with the flooded land compared with the same flood without the barriers.
- **Wildfire defences:** the camera glides along the sprinkler lines at the forest edge nearest the old town as their sprinklers start, then along a channel with its sprayers running. Then the wildfire runs, with the hexes burning, burnt, and the homes' hexes reached.
- **Browser runs:** flood, 1,358 ha flooded with the barriers vs 2,044 ha without (1,309 of 1,629 bank edges hold); wildfire, 1,415 hexes burnt and no homes' hexes reached.
- **Hot day:** the camera follows a pontoon street with cars in the morning. At 10:00 the pontoons are lowered, the channels fill from the Havel and the camera follows a channel with boats and vapour. Then it pulls back to show what the channels change, and the afternoon.
- Code: `twin/web/films.js` (the films), `flyTo` in `twin/web/app.js` (camera flights: about the ground's height, with easing for a glide), `setRise` in `twin/web/terrain-worker.js` (the barriers rising).

### Canals
Code: `twin/web/canals.js`, the canal part of `flood-sim.js`, and `twin/crates/pipeline/src/streets.rs` (`pipeline potsdam streets` writes `streets.bin`).
- **Street widths** come from OpenStreetMap. Each street uses the first of these that exists: its tagged width (`width:carriageway`, else `width`), else its `lanes` × a lane width for its class (German design widths: 2.75 m on residential streets up to 3.75 m on motorways), else the usual lane count for its class. Of the 1,819 km of drivable streets, 108 km have a tagged width and 373 km a lane count; the rest use the class. The panel shows this split for the streets you pick. Tunnels and bridges are never carved.
- **Carving:** each terrain cell (10 m) is lowered by the canal depth × the share of the cell the canal covers, using 16 sample points per cell. So the carved volume in the grid matches the canals' real volume (about 4% less than length × width × depth, because where streets meet the overlap is counted once). A canal narrower than 10 m shows as a shallower, 10 m wide trough. The canal bed follows the slope of the street. The drawn tiles are meshed again, and a blue ribbon marks each canal.
- **Flood:** the fluid reads, for each H3 hex, the volume carved into that hex's cells and which hex edges a canal crosses. A hex fills its canals first: its water surface stays in the canal until the canals are full, and only water above that stands on the land. Water flows from hex to hex along a canal even while it is below ground. Over land it flows only once it stands above ground. JRC's flood brings each hex the same volume of water as before, so the canals lower the standing water by what they hold and carry it on downhill. Water in canals outside the flood's own zone stays there instead of draining away.
- **Flood gates** sit wherever a hex with canals borders a river or lake hex (the canal's outlet, at least 4 m wide). Three modes, switchable while the flood runs:
  - **Automatic** (default): flap gates. Water leaves the canals for the river whenever the canal stands higher, and the river never comes in.
  - **Closed:** shut both ways.
  - **Open:** open both ways, so a rising river runs into the canals.

  A gate is a flood barrier on the bank: while shut it stops all water across its bank edge, along the canal and over the land, until the river rises over its crest and spills over. On the map each is a wall across the channel where it reaches the river, green while open and red while shut. **Fly to the gates** in the panel visits them in turn. The panel counts them and adds up the water that passed them each way.
- **Flood barriers along every bank** (a checkbox, with a crest height of 0.5–4 m over the land behind):
  - Every hex edge from the land to a river or lake gets a barrier, drawn as a wall along that edge: grey while it holds, orange where the river spills over. The gate mode applies to all of them.
  - Behind the barriers the fluid no longer fills the land up to JRC's flood map. Only the water that spills over arrives, with its volume kept, so a barrier holds back what it holds back.
  - The comparison fluid then runs the same physics without barriers. The panel and the damage readout ("barriers save …") compare against that.
  - In the 1-in-500 flood (browser run), barriers with a 1.2 m crest leave 1,748 ha flooded against 1,917 ha without; the river spills over 682 of 1,629 bank edges. With a 3 m crest, 273 ha stay flooded and the river spills over 53 edges.
  - Without the barriers the flood follows JRC as before (4,263 ha). The physics alone floods less, because the model's rivers rise 2 m for 400 simulated seconds, not for days.
- **Residual water** (switched on with the canals; a checkbox): when the flood goes off, the rivers fall back to their beds within 60 s and carry off whatever reaches them. The water on the land runs back over the ground and, where there are canals, into them and through the gates. Water with no way down stays: soaking away takes days, longer than the simulation runs. The pipes get a little friction (0.02 /s) so the water does not slosh for ever, and the recession runs at 60 simulated seconds a second for up to 3,000 s. With the checkbox off, the receding flood fades out as before.
- **Comparison:** while canals are on, a second fluid runs the same flood without them. The panel shows flooded land with and without canals, and how much water the canals hold. The building and resident counts come from JRC's static maps and do not change with the canals.
- **What it does to Potsdam** (Node runs on the committed data):
  - Streets ≥ 8 m (74 km), 2 m deep: carves 1.55 million m³, of which 1.2 million m³ lies inside the hex grid. The flooded land in the 1-in-500 flood (about 90 million m³ of water) barely changes. After it, 2,694 ha of residual water stays without canals, 2,679 ha with them (25 gates on Automatic, 0.39 million m³ drained to the rivers).
  - Every street ≥ 3 m (1,743 km), 5 m deep: carves 41 million m³. The 1-in-10 flood covers 2,012 ha instead of 2,244 ha. Its residual water drops from 1,644 ha to 1,464 ha with 762 gates on Automatic (−11 %, 17.9 million m³ drained), 1,519 ha with them closed, 1,473 ha with them open (open lets 5.6 million m³ of river water into the canals during the flood).
  - Most residual water lies in hollows below the rivers' normal level. Gates can't drain it by gravity; that would take pumps.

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
