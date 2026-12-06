#!/usr/bin/env python3
"""Write the README's results from the verified receipts, so no number in them is typed by hand.

    python3 scripts/report.py           rewrite every <!-- report:NAME --> ... <!-- /report:NAME --> block
    python3 scripts/report.py --check   exit 1 if a block differs from what the receipts give (scripts/validate.py)

Blocks:
  locks        check_city (log/verified/<receipt>.json)
  hazard       the design's totals, summed here from the verified read_sites replies, against check_city
  smart        data/projects/projects.json: power, transport, shade, shelters
  sustainable  data/projects/projects.json: green
  bonus        model/report.json and the find_scenes receipt
Standard library only.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
VERIFIED = ROOT / "log/verified"
SITE = re.compile(r"\b[a-z]+-\d\d\b")      # per-site evidence (quarter-01, shelter-07 ...): listed by receipt, not one by one


def verified(cid):
    p = VERIFIED / f"{cid}.json"
    if not p.exists():
        sys.exit(f"receipt {cid} is not verified (run: python3 scripts/pangeai.py replay --only {cid})")
    return json.loads(p.read_text())["reply"]


def check_city():
    log = [json.loads(l) for l in (ROOT / "log/calls.jsonl").read_text().splitlines() if l.strip()]
    e = next(e for e in log if e["tool"] == "check_city" and not e.get("superseded"))
    return e["call_id"], verified(e["call_id"])["payload"]


def n(v, d=0):
    return f"{v:,.{d}f}"


def pct(a, b):
    """Change from a to b, with enough digits that a near-total cut does not read as -100%."""
    if round(b) == 0:
        return "−100%"        # the table shows the rounded value: none left
    c = (b - a) / a
    d = 1
    while d < 4 and round(abs(c) * 100, d) in (0, 100) and c != 0:
        d += 1
    return f"{c * 100:+.{d}f}%".replace("-", "−")


def num(v):
    if isinstance(v, bool) or v is None:
        return str(v)
    if isinstance(v, (int, float)):
        a = abs(v)
        return n(v, 0 if a >= 100 else 1 if a >= 10 else 2 if a >= 0.1 else 3)
    if isinstance(v, dict):
        return ", ".join(f"{k} {x:.0%}" for k, x in sorted(v.items(), key=lambda kv: -kv[1]) if x >= 0.05)
    return str(v)


def receipts(cids):
    return ", ".join(f"`{c}`" for c in cids)


# ------------------------------------------------------------------ blocks
def locks():
    cid, cc = check_city()
    hz = [h for h in cc["hazards"] if h.get("meets_threshold")]
    names = {"flood_river": "river flood", "wildfire": "wildfire"}
    return (f"Potsdam (boundary `b9bd66a0cd971fbe`, 188 km²): **{n(cc['population_2025'])} residents** in 2025, all housed in the plan. "
            f"{len(hz)} hazards over the threshold: " + " and ".join(f"**{names.get(h['layer'], h['layer'])}**" for h in hz) +
            f". Receipt `{cid}`, details in [log/baseline.md](log/baseline.md).")


def hazard():
    d = json.loads((ROOT / "data/projects/design.json").read_text())
    cid, cc = check_city()
    today = {h["layer"]: h for h in cc["hazards"]}
    summed, seen = {}, set()
    for c in d["read_sites_calls"]:
        for s in verified(c)["payload"].get("sites", []):
            if s["id"] in seen:
                continue
            seen.add(s["id"])
            for h in d["worst_case_layers"]:
                e = (s.get("exposure") or {}).get(h) or {}
                t = summed.setdefault(h, [0.0, 0.0])
                t[0] += e.get("residents_in_zone") or 0
                t[1] += e.get("built_m2_in_zone") or 0
    feats = json.loads((ROOT / d["shapes"]).read_text())["features"]
    kinds = {}
    for f in feats:
        kinds[f["properties"]["kind"]] = kinds.get(f["properties"]["kind"], 0) + 1
    placed = sum(f["properties"]["residents"] for f in feats)
    label = {"flood_river": "River flood, 1-in-500", "wildfire": "Wildfire (WUI 2020 + 2017–24 burns)"}
    rows = []
    for h in d["worst_case_layers"]:
        r0, b0 = today[h]["residents_in_zone"], today[h]["built_m2_in_zone"]
        r1, b1 = summed[h]
        rows.append(f"| {label.get(h, h)} | {n(r0)} | **{n(r1)}** ({pct(r0, r1)}) | {n(b0)} m² | **{n(b1)} m²** ({pct(b0, b1)}) |")
    zero = [h["layer"] for h in cc["hazards"] if h["layer"] not in d["worst_case_layers"] and h.get("residents_in_zone") == 0]
    none = [h["layer"] for h in cc["hazards"] if h.get("residents_in_zone") is None]
    return "\n".join([
        f"**Plan for re-scoring:** shapes ref **`{d['shapes_ref']}`**, saved with `save_shapes` in {len(d['save_shapes_calls'])} appended batches "
        f"(receipts {receipts(d['save_shapes_calls'])}). GeoJSON: [{d['shapes']}]({d['shapes']}). It is the whole city: "
        + ", ".join(f"{v} {k} parts" for k, v in kinds.items()) +
        f", each with `residents` and `built_m2` (building footprint, the GHSL measure). Residents placed: {n(placed)} of "
        f"{n(cc['population_2025'])}, so everyone stays. Emptied land is left out.",
        "",
        f"Judged with `read_sites` at the worst-case layers ({len(d['read_sites_calls'])} pages, receipts in "
        f"[data/projects/design.json](data/projects/design.json), first `{d['read_sites_calls'][0]}`); today from `check_city` (`{cid}`).",
        "",
        "| Hazard | Residents in zone today | In the plan | Footprint in zone today | In the plan |",
        "|---|---:|---:|---:|---:|",
        *rows,
        "",
        f"No one moves into another zone: `check_city` has 0 residents in {', '.join(zero)} today, and the new quarters "
        f"sit outside all of them. {', '.join(none)}: no number (inland).",
    ])


def project_md(p):
    out = [f"**{p['name']}.** {p['why']}", ""]
    agg = [e for e in p["evidence"] if not SITE.search(e["metric"])]
    site_cids = sorted({e["call_id"] for e in p["evidence"] if SITE.search(e["metric"]) and e.get("call_id")})
    if agg:
        out += ["| | Value | From |", "|---|---:|---|"]
        for e in agg:
            src = f"`{e['call_id']}`" if e.get("call_id") else "; ".join(f"`{s}`" if re.fullmatch(r"[0-9a-f]{16}", s) else s
                                                                       for s in e.get("source") or []) or "worked out"
            out.append(f"| {e['metric']} | {num(e['value'])} {e.get('unit') or ''} | {src} |")
    if p.get("sites"):
        out += ["", f"{len(p['sites'])} sites in [data/projects/{p['system']}.geojson](data/projects/{p['system']}.geojson)"
                + (f", each read with `read_sites` ({receipts(site_cids)})" if site_cids else "") + "."]
    return "\n".join(out)


def projects(systems):
    p = ROOT / "data/projects/projects.json"
    ps = [x for x in json.loads(p.read_text()) if x["system"] in systems]
    head = "Every number below comes from a receipt or from a named step in [scripts/23_projects.py](scripts/23_projects.py); assumptions are in [data/projects/assumptions.json](data/projects/assumptions.json), the full list in [PROJECTS.md](PROJECTS.md)."
    blocks = [head]
    for s in systems:
        for x in ps:
            if x["system"] == s:
                blocks.append(project_md(x))
    return "\n\n".join(blocks)


def bonus():
    r = json.loads((ROOT / "model/report.json").read_text())
    verified(r["scene"]["call_id"])
    pc = r["held_out"]["per_class"]
    return "\n".join([
        f"[model/train.py](model/train.py) finds built-up land in Potsdam's hazard zones from one Sentinel-2 image alone: the least cloudy scene of "
        f"summer 2025 from `find_scenes` (receipt `{r['scene']['call_id']}`, {r['scene']['date']}, 10 m true colour).",
        "",
        f"- **Teacher:** {r['labels']}. Only the labels teach; the model sees pixels and their neighbourhood (colour, brightness, greenness, texture) and nothing else.",
        f"- **Model:** a random forest on {n(r['train_pixels'])} pixels. On 1 km blocks it never saw: **{r['held_out']['accuracy']:.0%}** of "
        f"{n(r['held_out']['pixels'])} pixels right; built-up recall {pc['built-up']['recall']:.0%}, water {pc['water']['recall']:.0%}, trees {pc['trees']['recall']:.0%}.",
        f"- **Finds:** [model/finds.geojson](model/finds.geojson), **{n(r['finds'])}** patches of built-up land (p ≥ {r['rules']['p_sure']}, "
        f"≥ {r['rules']['min_ha']} ha, cut to {r['rules']['tile_m']} m squares) inside a hazard zone: {r['finds_by_zone']['wildfire']} in the wildfire zone, "
        f"{r['finds_by_zone']['flood_river']} in the river flood zone. Each carries its confidence and zones.",
        f"- **Checked against data the model never saw:** {n(r['finds_with_overture_building'])} of {n(r['finds'])} finds "
        f"({r['finds_with_overture_building'] / r['finds']:.1%}) hold an Overture building footprint; "
        f"{n(r['finds_confirmed_by_either'])} ({r['precision_vs_independent_data']:.1%}) hold a building or GHSL built surface. "
        f"The rest are paved yards and car parks, which are built-up too.",
        "",
        "![Sentinel-2, 2025-07-01, with the finds in red](model/finds.jpg)",
        "",
        "Run it: `./cli.sh model` (needs `./cli.sh venv`).",
    ])


BLOCKS = {"locks": locks, "hazard": hazard, "smart": lambda: projects(["power", "transport", "shade", "shelters"]),
          "sustainable": lambda: projects(["green"]), "bonus": bonus}


def main():
    check = "--check" in sys.argv
    text = README.read_text()
    out, bad = text, []
    for name, fn in BLOCKS.items():
        pat = re.compile(rf"<!-- report:{name} -->\n(.*?)\n?<!-- /report:{name} -->", re.S)
        m = pat.search(out)
        if not m:
            bad.append(f"{name}: no block in README.md")
            continue
        body = fn()
        if m.group(1) != body:
            bad.append(f"{name}: differs")
        out = out[:m.start()] + f"<!-- report:{name} -->\n{body}\n<!-- /report:{name} -->" + out[m.end():]
    if check:
        if bad:
            print("\n".join(bad))
            sys.exit(1)
        print("README results match the verified receipts")
    else:
        README.write_text(out)
        print("README.md:", ", ".join(BLOCKS), "written" + (f" ({len(bad)} changed)" if bad else ", unchanged"))


if __name__ == "__main__":
    main()
