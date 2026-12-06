#!/usr/bin/env python3
"""Judge design v2 with PangeAI's own tools, the way the judges re-run it.

1. save_shapes: the whole 2031 city (data/projects/design_v2.geojson: 165 staying parts and 14 new
   quarters, every resident placed) as one shapes ref, in batches of at most 50 features and 2,000
   vertices, each batch appended to the last.
2. read_sites over that ref at the worst-case layers, page by page (next_offset).
3. data/projects/design.json: the ref, every receipt, and the totals per hazard summed from the replies,
   next to today's from check_city (receipt a1064478d4cc99c9).

Every call goes through scripts/pangeai.py, so its exact arguments, raw reply and receipt are logged.
Receipts are deterministic, so running this again reproduces the same call_ids.
`--from-log` skips the calls and rebuilds step 3 from the save_shapes and read_sites replies already
in log/calls.jsonl (last saved ref), so no new receipts are made.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import pangeai  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SHAPES = ROOT / "data/projects/design_v2.geojson"
OUT = ROOT / "data/projects/design.json"
REFS = ROOT / "data/projects/refs.json"
BOUNDARY = "b9bd66a0cd971fbe"
CHECK_CITY = "a1064478d4cc99c9"
WORST = ["flood_river", "wildfire"]          # the 1-in-500 river flood and wildfire: Potsdam's two real hazards
LAYERS = WORST + ["hot_days"]                # hot_days: 2041-2060 heat, read for the record (city-wide, 28 km)
MAX_F, MAX_V = 50, 2000


def vertices(g):
    c = g["coordinates"]
    return sum(len(r) for r in c) if g["type"] == "Polygon" else sum(len(r) for p in c for r in p)


def batches(features):
    cur, nv = [], 0
    for f in features:
        v = vertices(f["geometry"])
        if cur and (len(cur) == MAX_F or nv + v > MAX_V):
            yield cur
            cur, nv = [], 0
        cur.append(f)
        nv += v
    if cur:
        yield cur


def main():
    cl = pangeai.Client()
    feats = []
    for f in json.loads(SHAPES.read_text())["features"]:
        p = f["properties"]
        feats.append({"type": "Feature", "id": p["id"], "geometry": f["geometry"],
                      "properties": {"kind": p["kind"], "residents": p["residents"], "built_m2": p["built_m2"],
                                     **({"floors": p["floors"]} if p.get("floors") else {})}})
    ref, saves = None, []
    for i, b in enumerate(batches(feats)):
        args = {"features": b, **({"append_to": ref} if ref else {})}
        reply = cl.call("save_shapes", args)
        cid = pangeai.record("save_shapes", args, reply, f"design v2 batch {i + 1}: {b[0]['id']}..{b[-1]['id']}")
        ref = (reply.get("payload") or {}).get("shapes_ref") or (reply.get("payload") or {}).get("ref")
        if not ref:
            sys.exit(f"save_shapes gave no ref: {json.dumps(reply)[:400]}")
        saves.append(cid)
        print(f"save_shapes {cid} -> {ref} ({len(b)} features)")

    reads, replies, offset = [], [], 0
    while offset is not None:
        args = {"sites_ref": ref, "layers": LAYERS, "boundary_ref": BOUNDARY, **({"offset": offset} if offset else {})}
        reply = cl.call("read_sites", args)
        cid = pangeai.record("read_sites", args, reply, f"design v2 judged at the worst cases, from site {offset}")
        reads.append(cid)
        replies.append(reply)
        pl = reply.get("payload") or {}
        print(f"read_sites {cid}: {len(pl.get('sites', []))} sites, next {pl.get('next_offset')}")
        offset = pl.get("next_offset")
    write(ref, saves, reads, replies, feats)


def from_log():
    """Step 3 alone, from the replies logged by the last full run."""
    rows = [json.loads(l) for l in (ROOT / "log/calls.jsonl").read_text().splitlines() if l.strip()]
    saves = [r for r in rows if r["tool"] == "save_shapes" and "design v2" in (r.get("note") or "")]
    if not saves:
        sys.exit("no design v2 save_shapes in log/calls.jsonl: run without --from-log first")
    last = json.loads((ROOT / saves[-1]["raw"]).read_text())["reply"]["payload"]
    ref = last.get("shapes_ref") or last.get("ref")
    chain = [saves[-1]]
    for r in reversed(saves[:-1]):                  # walk append_to back to the first batch
        if chain[-1]["args"].get("append_to") is None:
            break
        chain.append(r)
    reads = [r for r in rows if r["tool"] == "read_sites" and r["args"].get("sites_ref") == ref and r["args"].get("layers") == LAYERS]
    replies = [json.loads((ROOT / r["raw"]).read_text())["reply"] for r in reads]
    feats = json.loads(SHAPES.read_text())["features"]
    write(ref, [r["call_id"] for r in reversed(chain)], [r["call_id"] for r in reads], replies, feats)


def write(ref, saves, reads, replies, feats):
    totals, sites, seen = {h: {"residents_in_zone": 0.0, "built_m2_in_zone": 0.0} for h in WORST}, [], set()
    for reply in replies:
        for s in (reply.get("payload") or {}).get("sites", []):
            if s["id"] in seen:
                continue
            seen.add(s["id"])
            row = {"id": s["id"], "residents": s.get("residents"), "outside_boundary": s.get("outside_boundary")}
            for h in WORST:
                e = (s.get("exposure") or {}).get(h) or {}
                totals[h]["residents_in_zone"] += e.get("residents_in_zone") or 0
                totals[h]["built_m2_in_zone"] += e.get("built_m2_in_zone") or 0
                row[h] = e.get("residents_in_zone")
            sites.append(row)

    cc = json.loads((ROOT / f"log/verified/{CHECK_CITY}.json").read_text())["reply"]["payload"]
    today = {h["layer"]: {"residents_in_zone": h["residents_in_zone"], "built_m2_in_zone": h["built_m2_in_zone"]}
             for h in cc["hazards"] if h["layer"] in WORST}
    OUT.write_text(json.dumps({
        "design": "v2, 2031: on PangeAI's H3 hexes (resolution 10)",
        "shapes": "data/projects/design_v2.geojson",
        "shapes_ref": ref,
        "save_shapes_calls": saves,
        "worst_case_layers": WORST,
        "read_sites_calls": reads,
        "residents_placed": round(sum(f["properties"]["residents"] for f in feats), 1),
        "judged_totals": {h: {k: round(v, 1) for k, v in t.items()} for h, t in totals.items()},
        "today": {**today, "call": CHECK_CITY},
        "sites": sites,
    }, indent=1))
    refs = json.loads(REFS.read_text()) if REFS.exists() else {}
    refs[ref] = {"what": "design v2 (2031), all 179 parts with residents", "calls": saves}
    REFS.write_text(json.dumps(refs, indent=1))
    for h in WORST:
        print(f"{h}: {totals[h]['residents_in_zone']:,.1f} residents in zone (today {today[h]['residents_in_zone']:,.1f})")


if __name__ == "__main__":
    from_log() if "--from-log" in sys.argv else main()
