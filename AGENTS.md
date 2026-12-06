# Agent instructions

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
