---
name: gather-call-ids
description: Collect every pangeai ID (tool call_ids/receipts, analysis_ids, boundary/shapes/file refs) from the repo and the pangeai MCP server and append the missing ones to pangeai_ids.txt at the repo root. Use when asked to gather, collect, sync, audit or log pangeai call IDs or receipts, or before submitting/committing challenge results.
---

# Gather pangeai call IDs

Goal: `pangeai_ids.txt` at the repo root lists every pangeai ID this project has produced. Rules are in `AGENTS.md`. The file is append-only. Never rewrite, reorder or delete existing lines, and never invent IDs.

Line format (tab-separated):
```
<id>\t<kind>\t<tool>\t<YYYY-MM-DD>\t<short note>
```
`kind` is `call` (a tool `call_id` or receipt), `analysis` (a chat `analysis_id`) or `ref` (`boundary_ref`, `shapes_ref`, `file_ref`, dataset or scene ID).

## Steps

1. **Sync from the repo** (deterministic, idempotent):
   ```sh
   python3 .claude/skills/gather-call-ids/scripts/sync_ids.py
   ```
   The script adds:
   - every `call_id` from `log/calls.jsonl`
   - every 16-hex `*_ref` value found in that file's `args` and `result`
   - every `call_id` or receipt cited in git-tracked text files

   It prints what it added.

2. **Sync from the pangeai server.** The MCP tools can't list past tool calls, but they can list chat analyses:
   - Load the tools with ToolSearch: `select:mcp__pangeai__search_chats,mcp__pangeai__get_analysis`.
   - Call `search_chats` with `limit: 50` and broad queries (`Potsdam`, the city name, `flood`, `wildfire`, `tile`, `analysis`). Follow `cursor` until it runs out. Also query with `status: "running"` and with `status: "waiting_for_input"`.
   - For every `analysis_id` not already in the file, append:
     `<analysis_id>\tanalysis\tsearch_chats\t<started_at date>\tchat <chat_id>: <prompt>`
   - If `get_analysis` digests mention new refs or dataset IDs, append them as `ref`.
   - If the server needs auth, run `mcp__pangeai__authenticate` and give the user the link.

3. **Check for unlogged calls in this session.** Any pangeai tool call made in the current conversation whose `call_id` isn't in `log/calls.jsonl` needs two things:
   - Append its full record to `log/calls.jsonl` with the fields `call_id`, `tool`, `args`, `data_version`, `ts`, `summary`, `result`.
   - Rerun step 1.

4. **Verify** there are no duplicate IDs:
   ```sh
   grep -v '^#' pangeai_ids.txt | cut -f1 | sort | uniq -d   # must print nothing
   ```
   Then report how many IDs of each kind are in the file and which ones were new this run.

Don't commit unless the user asks.
