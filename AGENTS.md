# Agent instructions

## The vision: pontoon streets

Keep the code, the README and every write-up in line with this vision.

- **What they are:** the wide streets of the redesigned Potsdam are floating pontoons. They rise and fall with the street level, and they can be locked in place.
- **Street mode** (normal days): the pontoons are raised to street level and locked. They are streets, and cars drive on them.
- **Channel mode** (floods): the pontoons are lowered to make room for channels. The channels take the flood water and carry it out through the flood gates into the rivers. Boats float on them, and people can swim in them.
- **Wildfire:** the pontoons are lowered too. The channels are flooded on purpose, and water sprayers along them wet the land beside them, so the fire cannot spread there.
- **Hot days:** the open water in the channels is a surface for evaporation, which cools the city around it.

Where it lives:
- `twin/web/traffic.js`: cars, boats and sprayers.
- `twin/web/canals.js`: carving the channels.
- `twin/web/flood-sim.js`: the channels and flood gates in the flood.
- `twin/web/fire-sim.js`: the wet hexes in the fire.
- `twin/web/hazards.js`: the Street / Channel / Auto switch.
- `twin/web/heat-sim.js`: the hot day: evaporation off the channels and the cooling it brings (a simple model; README "A hot day").
- `twin/web/films.js`: one film per hazard, flying low over the defences.
- twin/POTSDAM.md, section "Pontoon streets" (the twin guide; README links to it).

When something is not modelled (the pontoon structure, swimmers; for the heat: shade, the night, humidity), say so rather than implying it is.

## Log every pangeai ID

Every call to the pangeai MCP server (`mcp.pangeai.com`) returns IDs that count as receipts for the challenge. Record each one in `pangeai_ids.txt` at the repo root, right after the call returns.

- **What to record:** every `call_id` a tool returns (`find_place`, `check_city`, `list_layers`, `export_grid`, `export_features`, `read_sites`, `check_viability`, `save_shapes`, …). Also record:
  - each `analysis_id` from `start_analysis`, `search_chats` or `get_analysis`
  - each new `ref` you get back: `boundary_ref`, `shapes_ref`, `file_ref`, dataset or scene IDs
- To backfill or audit the file, use the `gather-call-ids` skill (`.claude/skills/gather-call-ids/`).
- **Format:** one line per ID, tab-separated:
  ```
  <id>\t<kind>\t<tool>\t<YYYY-MM-DD>\t<short note: what was asked / the result summary>
  ```
  `kind` is `call`, `analysis` or `ref`.
- **Append only.** Never delete, rewrite or reorder existing lines. Before adding an ID, check it isn't already in the file.
- Also append the full call record to `log/calls.jsonl`, using the fields the existing lines have: `call_id`, `tool`, `args`, `data_version`, `ts`, `summary`, `result`.
- When README.md or anything in `log/` quotes a number from pangeai, cite the `call_id` that produced it (for example "receipt `a1064478d4cc99c9`").
- Don't invent IDs. If a call fails or returns no ID, don't add a line for it.
