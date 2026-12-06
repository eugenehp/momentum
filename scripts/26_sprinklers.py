#!/usr/bin/env python3
"""Wildfire sprinklers: a wetting line along the forest edge for the people the 2031 design leaves in the
wildfire zone, each stretch fed by a pump at the nearest open water and run off a battery.

The judges' re-run keeps the wildfire zone fixed (WUI 2020 + 2017-24 burns), so this changes no Hazard-proof
number; it is the case, with data, for what protects the 2031 residents who stay at the forest's edge. It keeps
the forest standing instead of clearing a firebreak, which would cost green land and biodiversity.

  1. the edge: home cells in the wildfire zone in 2031 (people who stay, by data/derived/design_v2_cells.bin)
     that touch forest or shrubland (ESA WorldCover in PangeAI land_cover); the sprinkler line runs along it
  2. the people it covers: those living within ember_m of the forest in the zone
  3. systems: the edge cut by H3 resolution-7 hexes (~5 km²), each with a pump at the nearest open water
     cell, sized for its heads (flow, head, power, battery, water)
  4. every line hex and every pump read back with read_sites through scripts/pangeai.py, so the wildfire
     class, land cover, tree height and the pump's flood depth and distance to water are receipts

Writes data/projects/sprinklers.json (the schema of projects.json), data/projects/sprinklers.geojson and
data/projects/sprinklers_assumptions.json; with --twin also twin/web/data/potsdam/sprinklers.json, which the
twin's overlay draws in the wildfire view (twin/web/overlay.js).

    /tmp/simcity-venv/bin/python -I scripts/26_sprinklers.py [--twin [--twin-dir DIR]] [--dry]     (needs numpy, h3; calls PangeAI)
    then: python3 scripts/pangeai.py replay --only <the call_ids it prints>
"""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import h3
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pangeai  # noqa: E402
from grid import Grid  # noqa: E402

BOUNDARY = "b9bd66a0cd971fbe"
GRIDS = {"hazards": "3006536abf963ada", "landcover": "38180474ecad2fd5", "context": "7c8cc0f11d6ada25"}
DESIGN = "data/derived/design_v2_cells.bin"
STEP = "scripts/26_sprinklers.py"
IN_ZONE = 0.5
MAX_V = 1900   # read_sites takes at most 2,000 vertices a call
BATCH = 40     # and at most 50 sites

# assumptions, each with where it comes from (written to sprinklers_assumptions.json beside the numbers)
ASSUME = {
    "fuel_share": (0.5, "share of tree cover plus shrubland (ESA WorldCover in PangeAI land_cover) from which a 50 m cell counts as forest fuel"),
    "ember_m": (100, "m from the forest within which homes get the thickest ember shower and are counted as covered (assumption; embers fly farther, "
                     "but the first 30 m round a house decide most ignitions, the 'home ignition zone')"),
    "head_spacing_m": (15, "m between sprinkler heads along the line, so their wetted circles overlap"),
    "head_lps": (0.3, "L/s per head: about 18 L/min, an impact sprinkler at 3 bar (assumption)"),
    "pressure_m": (30, "m of head at the nozzle (3 bar)"),
    "run_h": (6, "hours the line runs: from the warning (about 1 h, data/projects/resilience_assumptions.json fire_lead_h) through the front "
                 "and the ember shower after it (assumption)"),
    "pump_eff": (0.7, "wire-to-water efficiency of the pump (as for the drainage pumps, data/projects/assumptions.json)"),
    "battery_reserve": (1.25, "battery sized at this many times the run's energy, so it still runs when the grid is down and the sky is smoky"),
    "tank_below_m": (300, "m of line under which a stretch gets a buried tank beside it instead of a main from open water"),
    "main_max_m": (1500, "m of main from open water at most; farther, the stretch gets a tank (filled from the mains between fires)"),
    "water_share": (0.5, "share of open water (land_cover) from which a 50 m cell is a pump's intake"),
}
A = {k: v for k, (v, _) in ASSUME.items()}

n = np.nan_to_num
hz = Grid(ROOT / "data/raw/grids/hazards_50m.tif")
lc = Grid(ROOT / "data/raw/grids/landcover_50m.tif")
cx = Grid(ROOT / "data/raw/grids/context_50m.tif")
H, W = hz.h, hz.w
lon = hz.tie[0] + (np.arange(W) + 0.5) * hz.scale[0]
lat = hz.tie[1] - (np.arange(H) + 0.5) * hz.scale[1]
M_LON, M_LAT = 111_320 * math.cos(math.radians(52.4)), 111_320
SIDE_EW = hz.scale[1] * M_LAT        # a cell's east and west sides, m (~50)
SIDE_NS = hz.scale[0] * M_LON        # its north and south sides, m (~30 at 52°N)

raw = (ROOT / DESIGN).read_bytes()
assert raw[:4] == b"DSG1"
cells = np.frombuffer(raw[44:], np.uint8).reshape(H, W)     # 0 stays, 1 left for the flood, 2 left for the forest, 3 a new quarter
pop31 = np.where(cells == 0, n(cx["population"]), 0.0)       # who still lives where they live today
elev = n(cx["elevation"])
wz = n(hz["wildfire:in_zone"]) >= IN_ZONE
fuel = (n(lc["land_cover:tree cover"]) + n(lc["land_cover:shrubland"])) >= A["fuel_share"]
water = n(lc["land_cover:water"]) >= A["water_share"]
homes = ((pop31 > 0.5) | (cells == 3)) & wz


def dilate(mask, metres):
    """Every cell within `metres` of a True cell."""
    out = mask.copy()
    ri, rj = int(metres / SIDE_NS) + 1, int(metres / SIDE_EW) + 1
    for dj in range(-rj, rj + 1):
        for di in range(-ri, ri + 1):
            if (di * SIDE_NS) ** 2 + (dj * SIDE_EW) ** 2 > metres ** 2:
                continue
            out[max(0, dj):H + min(0, dj), max(0, di):W + min(0, di)] |= mask[max(0, -dj):H - max(0, dj), max(0, -di):W - max(0, di)]
    return out


def shift(mask, dj, di):
    out = np.zeros_like(mask)
    out[max(0, dj):H + min(0, dj), max(0, di):W + min(0, di)] = mask[max(0, -dj):H - max(0, dj), max(0, -di):W - max(0, di)]
    return out


def hex_feature(c, fid, props):
    ring = [[round(x, 6), round(y, 6)] for y, x in h3.cell_to_boundary(c)]
    return {"type": "Feature", "id": fid, "geometry": {"type": "Polygon", "coordinates": [ring + [ring[0]]]}, "properties": props}


def point(fid, x, y, props):
    return {"type": "Feature", "id": fid, "geometry": {"type": "Point", "coordinates": [round(float(x), 6), round(float(y), 6)]}, "properties": props}


def nverts(f):
    g = f["geometry"]
    return 1 if g["type"] == "Point" else sum(len(r) for r in g["coordinates"])


def read(cl, sites, layers, note):
    """read_sites in calls of at most MAX_V vertices, page by page; returns {site id: (call_id, index, site)}."""
    idx, batch, nv = {}, [], 0
    for f in list(sites) + [None]:
        if batch and (f is None or nv + nverts(f) > MAX_V or len(batch) == BATCH):
            offset = 0
            while offset is not None:
                args = {"sites": batch, "layers": layers, "boundary_ref": BOUNDARY, **({"offset": offset} if offset else {})}
                reply = cl.call("read_sites", args)
                cid = pangeai.record("read_sites", args, reply, f"{note}, sites {batch[0]['id']}.. from {offset}")
                pl = reply.get("payload") or {}
                for k, s in enumerate(pl.get("sites", [])):
                    idx[s["id"]] = (cid, k, s)
                print(f"  read_sites {cid}: {len(pl.get('sites', []))} sites")
                offset = pl.get("next_offset")
            batch, nv = [], 0
        if f is not None:
            batch.append(f)
            nv += nverts(f)
    return idx


def ev(metric, idx, sid, layer, stats, unit=""):
    """A number read straight from a receipt: the first of `stats` the reply has for the layer."""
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
    twin = "--twin" in sys.argv
    cl = pangeai.Client()

    # ============================================================== 1. the edge and who it covers
    other_fuel = fuel & ~homes
    # the line's length in each home cell: its sides that face forest (north/south ~30 m, east/west ~50 m)
    side_m = homes * ((shift(other_fuel, 1, 0) + shift(other_fuel, -1, 0)) * SIDE_NS + (shift(other_fuel, 0, 1) + shift(other_fuel, 0, -1)) * SIDE_EW)
    front = side_m > 0
    covered = homes & dilate(fuel, A["ember_m"])
    stay_wz = float(pop31[homes].sum())
    print(f"homes in the wildfire zone in 2031: {homes.sum()} cells, {stay_wz:,.0f} people; "
          f"front {front.sum()} cells; covered {covered.sum()} cells, {pop31[covered].sum():,.0f} people")

    # ============================================================== 2. systems: the edge by H3 res-7 hex
    js, is_ = np.nonzero(front)
    by7, by9 = defaultdict(list), defaultdict(list)
    for j, i in zip(js, is_):
        by7[h3.latlng_to_cell(lat[j], lon[i], 7)].append((j, i))
        by9[h3.latlng_to_cell(lat[j], lon[i], 9)].append((j, i))
    cj, ci = np.nonzero(covered)
    cov7 = defaultdict(float)
    for j, i in zip(cj, ci):
        # each covered home cell goes to the system of its res-7 hex (or, below, the nearest one)
        cov7[h3.latlng_to_cell(lat[j], lon[i], 7)] += pop31[j, i]
    wj, wi = np.nonzero(water)
    wlon, wlat = lon[wi], lat[wj]

    systems = []
    for c7 in sorted(by7, key=lambda c: -len(by7[c])):
        pts = by7[c7]
        fl = np.array([lon[i] for _, i in pts]); fa = np.array([lat[j] for j, _ in pts])
        mx, my = fl.mean(), fa.mean()
        d = np.hypot((wlon - mx) * M_LON, (wlat - my) * M_LAT)
        k = int(np.argmin(d))
        line_m = float(sum(side_m[j, i] for j, i in pts))
        heads = math.ceil(line_m / A["head_spacing_m"])
        q_lps = heads * A["head_lps"]
        top = max(float(elev[j, i]) for j, i in pts)
        tank = line_m < A["tank_below_m"] or d[k] > A["main_max_m"]
        if tank:      # a short stretch, or far from water: a buried tank beside the line, its pump on it
            c = int(np.argmin(np.hypot((fl - mx) * M_LON, (fa - my) * M_LAT)))
            pump, lift, main = (float(fl[c]), float(fa[c])), 0.0, 0.0
        else:         # a pump at the nearest open water and a main up to the line
            pump, lift, main = (float(wlon[k]), float(wlat[k])), max(0.0, top - float(elev[wj[k], wi[k]])), float(d[k])
        head_m = A["pressure_m"] + lift
        kw = 1000 * 9.81 * (q_lps / 1000) * head_m / A["pump_eff"] / 1000
        systems.append({"id": f"sprinkler-{len(systems) + 1:02d}", "h3": c7, "front": pts, "line_m": line_m, "heads": heads, "q_lps": q_lps,
                        "lift_m": lift, "head_m": head_m, "kw": kw, "kwh": kw * A["run_h"] * A["battery_reserve"],
                        "water_m3": q_lps / 1000 * A["run_h"] * 3600, "main_m": main, "tank": tank,
                        "pump": pump, "people": cov7.get(c7, 0.0)})
    # covered homes in a res-7 hex with no front of its own: to the nearest system
    for c7, p in cov7.items():
        if c7 not in by7 and systems:
            la, lo = h3.cell_to_latlng(c7)
            s = min(systems, key=lambda s: math.hypot((s["pump"][0] - lo) * M_LON, (s["pump"][1] - la) * M_LAT))
            s["people"] += p
    print(f"{len(systems)} systems, {sum(s['line_m'] for s in systems) / 1000:.1f} km of line, {sum(s['heads'] for s in systems):,} heads")
    if "--dry" in sys.argv:      # the plan only, no calls
        for s in systems:
            print(f"  {s['id']}: {s['line_m']:.0f} m, {s['heads']} heads, {s['q_lps']:.0f} L/s, lift {s['lift_m']:.0f} m, {s['kw']:.0f} kW, "
                  f"{'tank ' + format(s['water_m3'], '.0f') + ' m³' if s['tank'] else 'main ' + format(s['main_m'], '.0f') + ' m'}, {s['people']:,.0f} people")
        print(f"line hexes (res 9): {len(by9)}")
        return

    # ============================================================== 3. read it all back
    line_sites = [hex_feature(c9, f"line-{k:03d}", {"cells": len(v)}) for k, (c9, v) in enumerate(sorted(by9.items()))]
    li = read(cl, line_sites, ["wildfire", "land_cover", "tree_height", "elevation"], "sprinklers: the forest-edge line hexes, wildfire class, land cover and trees")
    pump_sites = [point(f"spump-{k + 1:02d}", *s["pump"], {"system": s["id"]}) for k, s in enumerate(systems)]
    pi = read(cl, pump_sites, ["flood_river", "wildfire", "elevation", "land_cover", "distance_to:waterways", "distance_to:substations"],
              "sprinklers: the pumps at the nearest open water, flood depth, wildfire class and distance to water")

    # the line hexes really are at the wildfire edge: share of them read_sites puts in the zone
    in_zone = sum(1 for _, _, s in li.values() if (((s.get("exposure") or {}).get("wildfire") or {}).get("zone_share") or 0) > 0)
    line_cids = sorted({c for c, _, _ in li.values()})
    pump_cids = sorted({c for c, _, _ in pi.values()})
    evidence = []
    for k, s in enumerate(systems):
        sid = f"spump-{k + 1:02d}"
        for e in (ev(f"worst-case flood depth at {sid} (it sits at the water's edge; a fire pump is not needed in a flood)", pi, sid, "flood_river", ("value",), "m"),
                  ev(f"distance from {sid} to a waterway", pi, sid, "distance_to:waterways", ("km",), "km"),
                  ev(f"land cover at {sid} (its intake)", pi, sid, "land_cover", ("shares", "value"))):
            if e:
                evidence.append(e)
    for sid in sorted(li)[:6]:
        for e in (ev(f"wildfire class at {sid}", li, sid, "wildfire", ("shares", "value")),
                  ev(f"tallest trees at {sid}", li, sid, "tree_height", ("max",), "m")):
            if e:
                evidence.append(e)
    tot = lambda key: sum(s[key] for s in systems)
    src = [GRIDS["hazards"], GRIDS["landcover"], GRIDS["context"], DESIGN]
    evidence += [
        own("people living in the wildfire zone in 2031 (this grid)", stay_wz, "people", [GRIDS["hazards"], GRIDS["context"], DESIGN],
            "Σ 2025 population over the cells the design keeps (design 0) that are at least half in wildfire:in_zone"),
        own("of them within ember_m of the forest, covered by a line", float(pop31[covered].sum()), "people", src,
            "Σ population over those cells within ember_m of a fuel cell"),
        own("line hexes read", len(line_sites), "hexes", line_cids, "H3 res-9 hexes holding the line"),
        own("of them in the wildfire zone in read_sites", in_zone, "hexes", line_cids, "count with exposure.wildfire.zone_share > 0"),
        own("sprinkler systems", len(systems), "systems", src, "the line cut by H3 res-7 hex"),
        own("length of sprinkler line", tot("line_m") / 1000, "km", src, "Σ sides of home cells that face a forest cell (north/south ~30 m, east/west ~50 m)"),
        own("sprinkler heads", tot("heads"), "heads", src, "Σ ceil(line / head_spacing_m)"),
        own("water flow, all systems at once", tot("q_lps"), "L/s", src, "heads × head_lps"),
        own("water for one full run, all systems", tot("water_m3"), "m³", src, "flow × run_h"),
        own("pump power, all systems", tot("kw"), "kW", src, "Σ ρ g Q (pressure_m + rise from the intake to the highest front cell) / pump_eff"),
        own("battery for one full run, all systems", tot("kwh") / 1000, "MWh", src, "Σ kW × run_h × battery_reserve"),
        own("longest main from the water to its line", max((s["main_m"] for s in systems), default=0) / 1000, "km", src,
            "distance from the line's centre to the nearest open-water cell"),
        own("highest lift from the intake to the line", max((s["lift_m"] for s in systems), default=0), "m", [GRIDS["context"]],
            "highest front cell elevation − intake cell elevation"),
        own("forest cleared for it", 0, "ha", [GRIDS["landcover"], DESIGN],
            "the line is laid only on home cells (people live there in 2031), on the home side of each forest cell's edge; no forest cell is used"),
    ]
    big = max(systems, key=lambda s: s["people"]) if systems else None
    project = {
        "id": "resilience-sprinklers", "system": "resilience", "also": ["power", "green"],
        "name": f"{tot('line_m') / 1000:.0f} km of wildfire sprinklers along the forest edge",
        "why": "The plan still leaves people in the wildfire zone, and the judges' re-run keeps that zone fixed, so the homes at the forest edge are "
               f"made to survive a fire instead. A sprinkler line runs along every stretch where 2031 homes in the zone meet forest or shrubland: heads every "
               f"{A['head_spacing_m']} m wet the gardens, roofs and the edge of the trees through the front and the ember shower after it, which is when most "
               f"houses catch. Each stretch has a pump at the nearest open water (Potsdam's lakes and the Havel) and a battery charged by the city's solar, so "
               f"it runs for {A['run_h']} h when the grid fails. No forest is cleared, unlike a firebreak, so green land and biodiversity are kept. It does "
               "not stop a crown fire in the forest itself; it keeps sparks from turning into house fires."
               + (f" The largest system, {big['id']}, covers about {big['people']:,.0f} people." if big else ""),
        "sites": [s["id"] for s in pump_sites] + [s["id"] for s in line_sites], "sites_file": "data/projects/sprinklers.geojson", "evidence": evidence}

    # ============================================================== write
    geo = []
    for k, s in enumerate(systems):
        geo.append(point(f"spump-{k + 1:02d}", *s["pump"], {"kind": "sprinkler pump", "project": project["id"], "system": s["id"],
                                                            "q_lps": round(s["q_lps"], 1), "kw": round(s["kw"], 1), "battery_kwh": round(s["kwh"]),
                                                            "heads": s["heads"], "line_m": round(s["line_m"]), "people": round(s["people"])}))
        geo.append({"type": "Feature", "id": f"{s['id']}-line", "geometry": {"type": "MultiPoint", "coordinates": [[round(float(lon[i]), 6), round(float(lat[j]), 6)] for j, i in s["front"]]},
                    "properties": {"kind": "sprinkler line", "project": project["id"], "system": s["id"], "cell_m": [round(SIDE_NS), round(SIDE_EW)]}})
    geo += [dict(f, properties={**f["properties"], "kind": "sprinkler line hex", "project": project["id"]}) for f in line_sites]
    out = ROOT / "data/projects"
    (out / "sprinklers.json").write_text(json.dumps([project], indent=1, default=float))
    (out / "sprinklers.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": geo}))
    (out / "sprinklers_assumptions.json").write_text(json.dumps({k: {"value": v, "why": w} for k, (v, w) in ASSUME.items()}, indent=1))
    # residents per H3 res-10 hex, today and in 2031 (the hexes the twin's fire runs on), for scripts/fire_compare.mjs
    ppl = {"source": [GRIDS["context"], DESIGN], "step": f"{STEP}: Σ 2025 population per res-10 hex; 2031 keeps the cells the design keeps (design 0)",
           "today": defaultdict(float), "y2031": defaultdict(float)}
    for j, i in zip(*np.nonzero(n(cx["population"]) > 0.5)):
        c = h3.latlng_to_cell(lat[j], lon[i], 10)
        ppl["today"][c] += float(cx["population"][j, i])
        if pop31[j, i] > 0.5:
            ppl["y2031"][c] += float(pop31[j, i])
    (ROOT / "data/derived/people_hex10.json").write_text(json.dumps(ppl))
    if (out / "fire_sim.json").exists():     # the twin's fire with and without the line (scripts/fire_compare.mjs)
        fs = json.loads((out / "fire_sim.json").read_text())
        m = fs["mean"]
        project["evidence"] += [
            own(f"residents the twin's fire reaches, mean of {len(fs['runs'])} fire starts: today", m["today"], "people", ["data/projects/fire_sim.json"], fs["step"]),
            own("the same, 2031 design without the sprinklers", m["design"], "people", ["data/projects/fire_sim.json"], fs["step"]),
            own("the same, 2031 design with the sprinklers", m["sprinklers"], "people", ["data/projects/fire_sim.json"], fs["step"]),
            own("fewer residents reached thanks to the sprinklers", 100 * (1 - m["sprinklers"] / m["design"]), "%", ["data/projects/fire_sim.json"], "1 − with / without"),
        ]
        (out / "sprinklers.json").write_text(json.dumps([project], indent=1, default=float))
    if twin:
        # the twin's overlay (twin/web/overlay.js) draws the line and the pumps in the wildfire view; its
        # fire (fire-sim.js) treats the hexes the line wets as wet fuel in the redesign: the H3 res-10 hex of
        # each line cell and of the middle of each side it shares with the forest (the heads throw ~15 m)
        wet = set()
        for s in systems:
            for j, i in s["front"]:
                wet.add(h3.latlng_to_cell(lat[j], lon[i], 10))
                for dj, di in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    jj, ii = j + dj, i + di
                    if 0 <= jj < H and 0 <= ii < W and other_fuel[jj, ii]:
                        wet.add(h3.latlng_to_cell((lat[j] + lat[jj]) / 2, (lon[i] + lon[ii]) / 2, 10))
        tw = {"generated_by": STEP, "wet_h3": sorted(wet), "systems": [
            {"id": s["id"], "lon": s["pump"][0], "lat": s["pump"][1], "q_lps": round(s["q_lps"], 1), "kw": round(s["kw"], 1),
             "battery_kwh": round(s["kwh"]), "heads": s["heads"], "people": round(s["people"]),
             "line": [[round(float(lon[i]), 5), round(float(lat[j]), 5)] for j, i in s["front"]]} for s in systems]}
        dest = Path(sys.argv[sys.argv.index("--twin-dir") + 1]) if "--twin-dir" in sys.argv else ROOT / "twin/web/data/potsdam"
        (dest / "sprinklers.json").write_text(json.dumps(tw, separators=(",", ":")))
        print(f"twin: {len(wet)} wet hexes -> {dest / 'sprinklers.json'}")
    calls = sorted(line_cids + pump_cids)
    print(f"sprinklers.json: {project['name']} ({len(evidence)} numbers)")
    print("replay:", " ".join(calls))


if __name__ == "__main__":
    main()
