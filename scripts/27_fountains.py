#!/usr/bin/env python3
"""Fountains against the heat: a drinking fountain with a mist ring within a short walk of everyone in 2031
who lives on hot ground (little green, no tree canopy, or a new quarter), placed where they reach the most.

The 2041-2060 heat is a 28 km grid (hot_days, cooling degree days, receipt ceb76eb93d0a927a) and street heat
is not live yet, so the heat says how hot it gets and the ground says where it lands, as for the shade
project in scripts/23_projects.py:

  1. hot ground: 50 m cells with 2031 residents where greenness (NDVI) is under green_ndvi and trees are under
     tree_m, and every new quarter's cell (built up from 2031)
  2. sites: H3 res-9 hex centres (a square or street in each), chosen greedily by the residents on hot
     ground they bring within reach_m, until reach_target of them are covered or a fountain adds too few
  3. every fountain read back with read_sites through scripts/pangeai.py: greenness, tree height, land
     cover, flood depth (none sits in the flood zone), wildfire class and the 2041-2060 hot days

Writes data/projects/fountains.json (the schema of projects.json), data/projects/fountains.geojson and
data/projects/fountains_assumptions.json; with --twin also fountains.json for the twin's overlay (heat view).

    /tmp/simcity-venv/bin/python -I scripts/27_fountains.py [--twin [--twin-dir DIR]] [--dry]   (calls PangeAI)
    then: python3 scripts/pangeai.py replay --only <the call_ids it prints>
"""
import json
import math
import sys
from pathlib import Path

import h3
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pangeai  # noqa: E402
from grid import Grid  # noqa: E402

BOUNDARY = "b9bd66a0cd971fbe"
GRIDS = {"hazards": "3006536abf963ada", "context": "7c8cc0f11d6ada25"}
HEAT_POINT = "ceb76eb93d0a927a"          # hot_days and cooling_degree_days, 2041-2060
DESIGN = "data/derived/design_v2_cells.bin"
DESIGN_GEO = "data/projects/design_v2.geojson"
STEP = "scripts/27_fountains.py"
BATCH = 40     # read_sites takes at most 50 sites a call

ASSUME = {
    "green_ndvi": (0.4, "greenness (NDVI) under which a cell counts as hot ground (as the bonus model's park rule: 0.4 and up is green)"),
    "tree_m": (3, "m of tree height under which a cell has no canopy to stand under"),
    "reach_m": (250, "m to a fountain at most: a 3-4 minute walk on a hot afternoon"),
    "reach_target": (0.95, "share of the people on hot ground a fountain is to be within reach_m of"),
    "min_gain": (50, "people on hot ground a further fountain must newly reach, or the placing stops"),
    "mist_lph": (60, "L/h of water a fountain's mist ring sprays (about 20 fog nozzles at 3 L/h each; assumption)"),
    "run_h": (8, "hours a day the mist runs on a hot day (10:00-18:00)"),
    "pump_kw": (0.5, "kW of a fountain's recirculating pump and mist pump, from the city's solar"),
}
A = {k: v for k, (v, _) in ASSUME.items()}

n = np.nan_to_num
hz = Grid(ROOT / "data/raw/grids/hazards_50m.tif")
cx = Grid(ROOT / "data/raw/grids/context_50m.tif")
H, W = hz.h, hz.w
lon = hz.tie[0] + (np.arange(W) + 0.5) * hz.scale[0]
lat = hz.tie[1] - (np.arange(H) + 0.5) * hz.scale[1]
M_LON, M_LAT = 111_320 * math.cos(math.radians(52.4)), 111_320

raw = (ROOT / DESIGN).read_bytes()
assert raw[:4] == b"DSG1"
cells = np.frombuffer(raw[44:], np.uint8).reshape(H, W)     # 0 stays, 1 left for the flood, 2 left for the forest, 3 a new quarter
quarters = [f for f in json.loads((ROOT / DESIGN_GEO).read_text())["features"] if f["properties"]["kind"] == "new quarter"]
q_res = sum(f["properties"]["residents"] for f in quarters)
pop31 = np.where(cells == 0, n(cx["population"]), 0.0) + np.where(cells == 3, q_res / max(1, (cells == 3).sum()), 0.0)
fz = n(hz["flood_river:in_zone"]) >= 0.5
hot = (pop31 > 1) & (((n(cx["greenness"]) < A["green_ndvi"]) & (n(cx["tree_height"]) < A["tree_m"])) | (cells == 3))


def point(fid, x, y, props):
    return {"type": "Feature", "id": fid, "geometry": {"type": "Point", "coordinates": [round(float(x), 6), round(float(y), 6)]}, "properties": props}


def read(cl, sites, layers, note):
    """read_sites in calls of BATCH sites, page by page; returns {site id: (call_id, index, site)}."""
    idx = {}
    for b in range(0, len(sites), BATCH):
        part, offset = sites[b:b + BATCH], 0
        while offset is not None:
            args = {"sites": part, "layers": layers, "boundary_ref": BOUNDARY, **({"offset": offset} if offset else {})}
            reply = cl.call("read_sites", args)
            cid = pangeai.record("read_sites", args, reply, f"{note}, sites {part[0]['id']}.. from {offset}")
            pl = reply.get("payload") or {}
            for k, s in enumerate(pl.get("sites", [])):
                idx[s["id"]] = (cid, k, s)
            print(f"  read_sites {cid}: {len(pl.get('sites', []))} sites")
            offset = pl.get("next_offset")
    return idx


def ev(metric, idx, sid, layer, stats, unit=""):
    cid, k, s = idx[sid]
    v = (s.get("values") or {}).get(layer) or {}
    stat = next((x for x in stats if v.get(x) is not None), None)
    if stat is None:
        return None
    return {"metric": metric, "value": v[stat], "unit": unit, "call_id": cid, "path": f"payload.sites.{k}.values.{layer}.{stat}"}


def own(metric, value, unit, source, step):
    return {"metric": metric, "value": round(value, 3) if isinstance(value, float) else value, "unit": unit,
            "source": source, "step": f"{STEP}: {step}"}


def main():
    twin, dry = "--twin" in sys.argv, "--dry" in sys.argv
    js, is_ = np.nonzero(hot)
    w = pop31[js, is_]
    X, Y = lon[is_] * M_LON, lat[js] * M_LAT
    total = float(w.sum())
    # candidates: the res-9 hex centres of hot ground, off the flood zone
    cand = sorted({h3.latlng_to_cell(lat[j], lon[i], 9) for j, i in zip(js, is_)})
    cll = np.array([h3.cell_to_latlng(c) for c in cand])
    ok = np.array([not fz[int((hz.tie[1] - la) / hz.scale[1]), int((lo - hz.tie[0]) / hz.scale[0])] for la, lo in cll])
    cand, cll = [c for c, o in zip(cand, ok) if o], cll[ok]
    CX, CY = cll[:, 1] * M_LON, cll[:, 0] * M_LAT
    R = A["reach_m"]
    covered, chosen = np.zeros(len(w), bool), []
    while covered.dot(w) / total < A["reach_target"]:
        u = ~covered
        ux, uy, uw = X[u], Y[u], w[u]
        gains = np.array([uw[np.hypot(ux - CX[k], uy - CY[k]) < R].sum() for k in range(len(cand))])
        k = int(gains.argmax())
        if gains[k] < A["min_gain"]:
            break
        newly = np.hypot(X - CX[k], Y - CY[k]) < R
        chosen.append((k, float(w[newly & ~covered].sum()), float(w[newly].sum())))
        covered |= newly
    reach = float(covered.dot(w))
    print(f"hot ground: {hot.sum()} cells, {total:,.0f} people; {len(chosen)} fountains reach {reach:,.0f} ({100 * reach / total:.1f}%)")
    if dry:
        return

    heat = json.loads((ROOT / f"log/verified/{HEAT_POINT}.json").read_text())["reply"]["payload"]["sites"][0]["values"]
    hot_days = heat["hot_days"]["value"]
    sites = [point(f"fountain-{m + 1:03d}", cll[k][1], cll[k][0], {"kind": "fountain", "h3": cand[k], "new_people": round(g), "people_in_reach": round(r)})
             for m, (k, g, r) in enumerate(chosen)]
    cl = pangeai.Client()
    fi = read(cl, sites, ["greenness", "tree_height", "land_cover", "flood_river", "wildfire", "hot_days"],
              "fountains against the heat: green, canopy, land cover, flood and hot days at each")
    cids = sorted({c for c, _, _ in fi.values()})
    dry_sites = sum(1 for _, _, s in fi.values() if not (((s.get("values") or {}).get("flood_river") or {}).get("value") or 0) > 0)
    evidence = []
    for s in sites[:8]:
        for e in (ev(f"greenness at {s['id']}", fi, s["id"], "greenness", ("value", "mean")),
                  ev(f"tallest trees at {s['id']}", fi, s["id"], "tree_height", ("value", "max"), "m")):
            if e:
                evidence.append(e)
    water = len(sites) * A["mist_lph"] * A["run_h"] * hot_days / 1000
    evidence += [
        {"metric": "days a year above 35 °C, 2041-2060", "value": hot_days, "unit": "days", "call_id": HEAT_POINT,
         "path": "payload.sites.0.values.hot_days.value"},
        own("2031 residents on hot ground", total, "people", [GRIDS["context"], DESIGN, DESIGN_GEO],
            "Σ 2031 residents of cells under green_ndvi and tree_m, and of the new quarters' cells"),
        own("fountains", len(sites), "fountains", [GRIDS["context"], GRIDS["hazards"], DESIGN], "greedy over res-9 hex centres off the flood zone, by people newly within reach_m"),
        own("of them within reach_m", reach, "people", [GRIDS["context"], DESIGN], "Σ residents of hot cells within reach_m of a fountain"),
        own("share of the people on hot ground within reach", 100 * reach / total, "%", [GRIDS["context"], DESIGN], "within reach / on hot ground"),
        own("people per fountain", reach / max(1, len(sites)), "people", [GRIDS["context"], DESIGN], "within reach / fountains"),
        own("fountains read with no flood water at their spot", dry_sites, "fountains", cids, "count with flood_river value 0 or none"),
        own("mist water on the hot days, all fountains", water, "m³ a year", [HEAT_POINT], "fountains × mist_lph × run_h × hot days / 1000"),
        own("pump power, all fountains at once", len(sites) * A["pump_kw"], "kW", ["data/projects/fountains_assumptions.json"], "fountains × pump_kw"),
    ]
    project = {
        "id": "shade-fountains", "system": "shade", "also": ["power"],
        "name": f"{len(sites)} drinking and mist fountains within {A['reach_m']} m of the people on hot ground",
        "why": f"The 2041-2060 summers bring about {hot_days:.0f} days a year above 35 °C. The people most exposed live where there is little green and no "
               "canopy, and in the new quarters, which are built up from day one. Each fountain stands on a square or street at the centre of an H3 hex: "
               "a drinking tap, a shallow splash basin that recirculates, and a mist ring that cools the air around it by evaporation on the hot "
               f"afternoons. They are placed one by one where they bring the most of those people within a {A['reach_m']} m walk, none in the flood zone. "
               "They complement the shade project's trees: trees cool for decades once grown, fountains from the first summer.",
        "sites": [s["id"] for s in sites], "sites_file": "data/projects/fountains.geojson", "evidence": evidence}

    out = ROOT / "data/projects"
    (out / "fountains.json").write_text(json.dumps([project], indent=1, default=float))
    (out / "fountains.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": sites}))
    (out / "fountains_assumptions.json").write_text(json.dumps({k: {"value": v, "why": w} for k, (v, w) in ASSUME.items()}, indent=1))
    if twin:
        dest = Path(sys.argv[sys.argv.index("--twin-dir") + 1]) if "--twin-dir" in sys.argv else ROOT / "twin/web/data/potsdam"
        tw = {"generated_by": STEP, "reach_m": A["reach_m"], "fountains": [
            {"id": s["id"], "lon": s["geometry"]["coordinates"][0], "lat": s["geometry"]["coordinates"][1], "people": s["properties"]["people_in_reach"]} for s in sites]}
        (dest / "fountains.json").write_text(json.dumps(tw, separators=(",", ":")))
        print(f"twin: {len(sites)} fountains -> {dest / 'fountains.json'}")
    print(f"fountains.json: {project['name']} ({len(evidence)} numbers)")
    print("replay:", " ".join(cids))


if __name__ == "__main__":
    main()
