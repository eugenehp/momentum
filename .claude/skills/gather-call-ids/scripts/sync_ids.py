#!/usr/bin/env python3
"""Append pangeai IDs found in the repo to pangeai_ids.txt (append-only, deduplicated).

Sources: log/calls.jsonl (call_id + any *_ref values in args) and every git-tracked
text file mentioning a call_id / receipt. Prints what it added.
Usage: python3 sync_ids.py [repo_root]
"""
import json, re, subprocess, sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
ids_file = root / "pangeai_ids.txt"
HEADER = ("# pangeai IDs for this project. One per line: <id>\\t<kind>\\t<tool>\\t<date>\\t<note>\n"
          "# kind = call (tool call_id / receipt) | analysis (chat analysis_id) | ref (boundary/shapes ref)\n\n")

existing = set()
if ids_file.exists():
    for line in ids_file.read_text().splitlines():
        if line and not line.startswith("#"):
            existing.add(line.split("\t", 1)[0])

new = []
def add(i, kind, tool, date, note):
    if i in existing:
        return
    existing.add(i)
    new.append(f"{i}\t{kind}\t{tool}\t{date}\t{' '.join(str(note).split())[:120]}")

def refs(obj, tool, date):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.endswith("_ref") and isinstance(v, str) and re.fullmatch(r"[0-9a-f]{16}", v):
                add(v, "ref", tool, date, f"{k} from {tool} call")
            else:
                refs(v, tool, date)
    elif isinstance(obj, list):
        for v in obj:
            refs(v, tool, date)

calls = root / "log" / "calls.jsonl"
if calls.exists():
    for line in calls.read_text().splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        add(d["call_id"], "call", d.get("tool", "?"), d.get("ts", ""), d.get("summary", ""))
        refs(d.get("args"), d.get("tool", "?"), d.get("ts", ""))
        refs(d.get("result"), d.get("tool", "?"), d.get("ts", ""))

pat = re.compile(r"(?:call_id|receipt)\W{0,6}([0-9a-f]{16})\b")
files = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True).stdout.split()
for f in files:
    p = root / f
    if p.name == "pangeai_ids.txt" or p.suffix in {".bin", ".png", ".jpg", ".zst", ".gz", ".tif"}:
        continue
    try:
        text = p.read_text()
    except (UnicodeDecodeError, OSError):
        continue
    for m in pat.finditer(text):
        add(m.group(1), "call", "?", "", f"cited in {f}")

if new:
    with ids_file.open("a") as fh:
        if ids_file.stat().st_size == 0:
            fh.write(HEADER)
        fh.write("\n".join(new) + "\n")
print(f"added {len(new)} id(s)")
for l in new:
    print("  " + l)
