#!/usr/bin/env python3
"""Write the README's results from the verified receipts, so no number in them is typed by hand.

    python3 scripts/report.py           rewrite every <!-- report:NAME --> ... <!-- /report:NAME --> block
    python3 scripts/report.py --check   exit 1 if a block differs from what the receipts give (scripts/validate.py)

Blocks:
  locks        check_city (log/verified/<receipt>.json)
  hazard       the design's totals, summed here from the verified read_sites replies, against check_city
  smart        data/projects/projects.json: power, transport, shade, shelters
  resilience   data/projects/resilience.json (scripts/25_resilience.py): the grid and the railway above the flood, warning
  sustainable  data/projects/projects.json: green
  bonus        model/report.json and the find_scenes receipt
and twin/web/data/potsdam/scorecard.json (today against 2031 per category, with receipts) for twin/web/scorecard.js
Standard library only.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
VERIFIED = ROOT / "log/verified"
SITE = re.compile(r"\b[a-z]+-\d{1,4}\b")      # per-site evidence (quarter-01, shelter-07 ...): listed by receipt, not one by one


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
    if isinstance(v, float) and v.is_integer() and abs(v) >= 1:
        v = int(v)
    if isinstance(v, int):
        return n(v)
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


def cites(sources, site_cids):
    """A row's sources; the per-site reads (listed once under the table) are not repeated in every row."""
    rec = [x for x in sources if re.fullmatch(r"[0-9a-f]{16}", x)]
    other = [x for x in sources if x not in rec]
    shown = [f"`{x}`" for x in rec if x not in site_cids]
    if len(rec) > len(shown):
        shown.append(f"the {len(rec) - len(shown)} site reads below")
    return "; ".join(shown + other) or "worked out"


def project_md(p):
    out = [f"**{p['name']}.** {p['why']}", ""]
    agg = [e for e in p["evidence"] if not SITE.search(e["metric"])]
    site_cids = sorted({e["call_id"] for e in p["evidence"] if SITE.search(e["metric"]) and e.get("call_id")})
    if agg:
        out += ["| | Value | From |", "|---|---:|---|"]
        for e in agg:
            src = f"`{e['call_id']}`" if e.get("call_id") else cites(e.get("source") or [], site_cids)
            out.append(f"| {e['metric']} | {num(e['value'])} {e.get('unit') or ''} | {src} |")
    if p.get("sites"):
        f = p.get("sites_file") or f"data/projects/{p['system']}.geojson"
        out += ["", f"{len(p['sites'])} sites in [{f}]({f})"
                + (f", each read with `read_sites` ({receipts(site_cids)})" if site_cids else "") + "."]
    return "\n".join(out)


def projects(systems, script="scripts/23_projects.py", assumptions="data/projects/assumptions.json"):
    ps = []
    for f in ("projects.json", "resilience.json", "sprinklers.json", "fountains.json", "firesafe.json"):
        p = ROOT / "data/projects" / f
        if p.exists():
            ps += [x for x in json.loads(p.read_text()) if x["system"] in systems]
    def links(xs):
        ls = [f"[{x}]({x})" for x in ([xs] if isinstance(xs, str) else xs)]
        return ", ".join(ls[:-1]) + " and " + ls[-1] if len(ls) > 1 else ls[0]
    head = (f"Every number below comes from a receipt or from a named step in {links(script)}; assumptions are in "
            f"{links(assumptions)}, the full list in [PROJECTS.md](PROJECTS.md).")
    blocks = [head]
    for s in systems:
        for x in ps:
            if x["system"] == s:
                blocks.append(project_md(x))
    return "\n\n".join(blocks)


def model_md(r, finds, title):
    """One bonus model's block, from its report (model/report*.json)."""
    scenes = [r["scene"]["call_id"]] + list((r["scene"].get("also") or {}).values())
    for c in scenes:
        verified(c)
    h = r["held_out"]
    rows = "\n".join(f"| {c} | {v['precision']:.0%} | {v['recall']:.0%} | {n(v['test_pixels'])} |" for c, v in h["per_class"].items())
    by = r.get("finds_by_class") or {}
    px = f", {r['pixel_m']} m pixels" if r.get("pixel_m") else ""
    return "\n".join([
        f"**{title}: {r.get('model', '')}**{px}. "
        + (f"Input: {r['source']}; cut to the box of the Sentinel-2 scene " + ", ".join(f"`{c}`" for c in scenes) + " (`find_scenes`)."
           if r.get("source") and "sentinel" not in r["source"].lower()
           else "Images from `find_scenes`: " + ", ".join(f"`{c}`" for c in scenes) + f" (main scene {r['scene']['date']})."),
        "",
        f"- **Teacher:** {r['labels']}. The model sees only the image's pixels.",
        f"- **Held out** (areas it never trained on): **{h['accuracy']:.0%}** of {n(h['pixels'])} pixels right, on {n(r['train_pixels'])} training pixels.",
        "",
        "| Class | Precision | Recall | Test pixels |",
        "|---|---:|---:|---:|",
        rows,
        "",
        f"- **Finds:** [{finds}]({finds}), **{n(r['finds'])}** inside a hazard zone"
        + (" (" + ", ".join(f"{v:,} {k}" for k, v in by.items()) + ")" if by else "") +
        f"; {r['finds_by_zone'].get('wildfire', 0):,} in the wildfire zone, {r['finds_by_zone'].get('flood_river', 0):,} in the river flood zone. "
        "Each find lists the H3 hexagons it covers.",
        f"- **Checked against data the model never saw:** {n(r['finds_confirmed_by_either'])} of {n(r['finds'])} finds "
        f"({r['precision_vs_independent_data']:.1%}) hold up, by class: a building needs an Overture footprint, liveable land a footprint or "
        "GHSL built surface, a park greenness (NDVI) of 0.4 or more or trees of 3 m or more, a building site NDVI under 0.4.",
    ])


def bonus():
    """The bonus models, from model/report.json (and model/report_hr.json once the high-res model has run)."""
    code = sorted(str(q.relative_to(ROOT)) for q in (ROOT / "model").glob("*.py"))
    parts = ["Models that read imagery alone, code in " + ", ".join(f"[{c}]({c})" for c in code) + ". "
             "The judges draw 10 finds at random; ten drawn the same way, with our own check of each, are in [model/report.json](model/report.json)."]
    for f, finds, title in (("report.json", "model/finds.geojson", "Sentinel-2, 10 m"), ("report_hr.json", "model/finds_hr.geojson", "Aerial photos, high resolution")):
        if (ROOT / "model" / f).exists():
            parts.append(model_md(json.loads((ROOT / "model" / f).read_text()), finds, title))
    for img, alt in (("finds.jpg", "The finds over the Sentinel-2 image, by class"), ("finds_hr.jpg", "The high-resolution finds over the aerial photos, by class")):
        if (ROOT / "model" / img).exists():
            parts.append(f"![{alt}](model/{img})")
    parts.append("Run it: `./cli.sh model`.")
    return "\n\n".join(parts)


# ------------------------------------------------------------------ the twin's scorecard
SCORECARD = ROOT / "twin/web/data/potsdam/scorecard.json"
REPO = "https://github.com/fidoriel/momentum/blob/main/"


def scorecard():
    """Today against 2031, per judged category, each number with its receipts (twin/web/scorecard.js)."""
    d = json.loads((ROOT / "data/projects/design.json").read_text())
    cid, cc = check_city()
    today = {h["layer"]: h for h in cc["hazards"]}
    J = d["judged_totals"]
    ps = []
    for f in ("projects.json", "resilience.json", "sprinklers.json", "fountains.json", "firesafe.json"):
        if (ROOT / "data/projects" / f).exists():
            ps += json.loads((ROOT / "data/projects" / f).read_text())

    def pv(pid, metric):
        p = next((x for x in ps if x["id"] == pid), None)
        e = p and next((e for e in p["evidence"] if e["metric"] == metric), None)
        if not e:
            return None, []
        return e["value"], [e["call_id"]] if e.get("call_id") else [x for x in e.get("source") or [] if re.fullmatch(r"[0-9a-f]{16}", x)]

    judged = [cid] + d["save_shapes_calls"][:1] + d["read_sites_calls"][:1]   # today, the plan saved, the plan read
    rows = [
        {"cat": "Hazard-proof", "what": "People in the worst-case river flood", "today": today["flood_river"]["residents_in_zone"],
         "plan": J["flood_river"]["residents_in_zone"], "unit": "people", "better": "lower", "receipts": judged},
        {"cat": "Hazard-proof", "what": "Building footprint in the river flood", "today": today["flood_river"]["built_m2_in_zone"],
         "plan": J["flood_river"]["built_m2_in_zone"], "unit": "m²", "better": "lower", "receipts": judged},
        {"cat": "Hazard-proof", "what": "People in the wildfire zone", "today": today["wildfire"]["residents_in_zone"],
         "plan": J["wildfire"]["residents_in_zone"], "unit": "people", "better": "lower", "receipts": judged},
        {"cat": "Hazard-proof", "what": "Building footprint in the wildfire zone", "today": today["wildfire"]["built_m2_in_zone"],
         "plan": J["wildfire"]["built_m2_in_zone"], "unit": "m²", "better": "lower", "receipts": judged},
    ]

    def row(cat, what, pid, metric, unit, today_v=None, scale=1, better="higher"):
        v, rc = pv(pid, metric)
        if v is not None:
            rows.append({"cat": cat, "what": what, "today": today_v, "plan": v * scale, "unit": unit, "better": better, "receipts": rc})

    row("Smart", "Power made in the city", "power-balance", "share of demand made in the city", "%", scale=100)
    row("Smart", "People with a rail halt in their quarter", "transport-halts", "residents with a halt in their quarter", "people")
    row("Smart", "Street trees planted where the heat lands", "shade-trees-water", "street trees to plant", "trees")
    row("Smart", "Shelter places on safe ground", "shelters", "shelter places", "places")
    row("Smart", "Substations raised above the flood", "resilience-substations", "of them with water at their spot in read_sites", "substations")
    row("Smart", "Railway raised above the flood", "resilience-rail", "length in the flood zone", "km")
    gt, _ = pv("green-land", "green land today")
    row("Sustainable", "Green land", "green-land", "green land in 2031", "ha", today_v=gt)
    bt, _ = pv("green-land", "biomass carbon today")
    row("Sustainable", "Above-ground biomass carbon", "green-land", "biomass carbon in 2031, before regrowth", "t C", today_v=bt)
    if (ROOT / "model/report.json").exists():
        r = json.loads((ROOT / "model/report.json").read_text())
        rows.append({"cat": "Bonus", "what": "Model finds held by independent data", "today": None, "plan": 100 * r["precision_vs_independent_data"],
                     "unit": "%", "better": "higher", "receipts": [r["scene"]["call_id"]], "note": f"{r['finds']:,} finds from Sentinel-2 alone"})
    log = {json.loads(l)["call_id"]: json.loads(l) for l in (ROOT / "log/calls.jsonl").read_text().splitlines() if l.strip()}
    receipts = {c: {"tool": log[c]["tool"], "what": (log[c].get("note") or log[c].get("summary") or "")[:140],
                    "raw": f"{REPO}log/raw/{c}.json", "verified": (VERIFIED / f"{c}.json").exists()}
                for r in rows for c in r["receipts"] if c in log}
    for r in rows:
        r["receipts"] = [c for c in r["receipts"] if c in receipts]
    return {"generated_by": "scripts/report.py from verified receipts", "shapes_ref": d["shapes_ref"],
            "receipts_log": f"{REPO}log/RECEIPTS.md", "rows": rows, "receipts": receipts}


BLOCKS = {"locks": locks, "hazard": hazard, "smart": lambda: projects(["power", "transport", "shade", "shelters"], ("scripts/23_projects.py", "scripts/27_fountains.py"),
                                                   ("data/projects/assumptions.json", "data/projects/fountains_assumptions.json")),
          "resilience": lambda: projects(["resilience"], ("scripts/25_resilience.py", "scripts/26_sprinklers.py", "scripts/28_firesafe.py"),
                                         ("data/projects/resilience_assumptions.json", "data/projects/sprinklers_assumptions.json",
                                          "data/projects/firesafe_assumptions.json")), "sustainable": lambda: projects(["green"]), "bonus": bonus}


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
    card = json.dumps(scorecard(), indent=1, default=float) + "\n"
    if not SCORECARD.exists() or SCORECARD.read_text() != card:
        bad.append("twin scorecard.json: differs")
    if check:
        if bad:
            print("\n".join(bad))
            sys.exit(1)
        print("README results match the verified receipts")
    else:
        README.write_text(out)
        SCORECARD.write_text(card)
        print("README.md:", ", ".join(BLOCKS), "written" + (f" ({len(bad)} changed)" if bad else ", unchanged"))


if __name__ == "__main__":
    main()
