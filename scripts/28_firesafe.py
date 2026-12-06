#!/usr/bin/env python3
"""Fire-safe forest edge: four measures so the people the 2031 design leaves in the wildfire zone survive a
fire, beside the sprinkler line (scripts/26_sprinklers.py), the defensible space round the grid and the
shelters (scripts/25_resilience.py).

The judges' re-run keeps the wildfire zone fixed (WUI 2020 + 2017-24 burns), so none of this changes a
Hazard-proof number: it is the case, with data and working, that the organizers said they would weigh. No
forest is cleared, so green land and biodiversity are kept (the Sustainable score).

  1. retrofits: every home that stays in the wildfire zone in 2031 (PangeAI building footprints, the design's
     cells) gets ember-proof vents, gutter guards and a 1.5 m non-combustible strip round the walls; those
     within ember_m of the forest go first. The H3 res-8 hexes holding most of them are read with read_sites.
  2. early detection: smoke-camera towers on the highest ground, placed greedily until every forest and
     shrubland cell in the wildfire zone is within view_km of one; read with read_sites (elevation, trees,
     wildfire class, distance to a substation for power).
  3. fuel management without clear-cutting: the strip of forest along the sprinkler line is thinned of its
     undergrowth and grazed, the canopy kept; the biomass carbon it removes is counted against Sustainable.
  4. firefighting water: a suction point at open water, or a buried tank, within reach_m of every stretch of
     the forest edge, sized by the German fire-water rule of thumb (DVGW W 405); read with read_sites.

Writes data/projects/firesafe.json (the schema of projects.json), data/projects/firesafe.geojson and
data/projects/firesafe_assumptions.json; with --twin also twin/web/data/potsdam/firesafe.json, which the twin's
overlay draws in the 2031 wildfire view (twin/web/overlay.js).

    /tmp/simcity-venv/bin/python -I scripts/28_firesafe.py [--twin [--twin-dir DIR]] [--dry]   (calls PangeAI)
    then: python3 scripts/pangeai.py replay --only <the call_ids it prints>
"""
import importlib.util
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import h3
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("sprinklers", ROOT / "scripts/26_sprinklers.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)       # the grids, the 2031 homes in the zone, the fuel and the helpers
import pangeai  # noqa: E402

STEP = "scripts/28_firesafe.py"
BUILDINGS = "0bbec20fe355bb6d"    # export_features buildings (data/raw/features/buildings.geojson)
G, DESIGN = S.GRIDS, S.DESIGN

ASSUME = {
    "min_house_m2": (30, "m² of footprint from which a building is a home to retrofit (smaller ones are sheds and garages)"),
    "retrofit_eur": (6000, "€ per house: ember-proof mesh on vents, gutter guards, sealed eaves and a 1.5 m gravel strip round the walls "
                           "(assumption, order of magnitude; most German roofs are already hard roofing under the building codes, so roofs "
                           "are replaced only where they are not)"),
    "ember_m": (S.A["ember_m"], "m from the forest within which homes go first (as the sprinklers, data/projects/sprinklers_assumptions.json)"),
    "read_hexes": (40, "H3 res-8 hexes with the most homes to retrofit, read with read_sites"),
    "view_km": (8, "km a smoke camera on a tower above the canopy sees a smoke plume (assumption; automated systems in Brandenburg's "
                   "forests work at this range or more), line of sight not modelled"),
    "tower_m": (40, "m tower height, above the tallest trees"),
    "detect_min": (10, "min from ignition to an automated camera alarm (assumption)"),
    "report_min": (30, "min from ignition to the first call from the public without cameras (assumption)"),
    "strip_m": (30, "m of forest along the sprinkler line thinned of its undergrowth (the home ignition zone's outer ring)"),
    "understory_share": (0.1, "share of a forest cell's biomass carbon in undergrowth and dead wood that thinning removes (assumption)"),
    "graze_per_ha": (2, "sheep or goats grazing the strip per ha, in turns through the season (assumption)"),
    "reach_m": (300, "m from the forest edge within which firefighting water must be (fire-water supply within 300 m, DVGW W 405)"),
    "fire_m3h": (96, "m³/h of firefighting water for 2 h (DVGW W 405, residential areas)"),
    "supply_h": (2, "hours the supply must last (DVGW W 405)"),
}
A = {k: v for k, (v, _) in ASSUME.items()}
n, lon, lat, H, W = S.n, S.lon, S.lat, S.H, S.W
M_LON, M_LAT = S.M_LON, S.M_LAT
CELL_HA = S.SIDE_NS * S.SIDE_EW / 10_000


def own(metric, value, unit, source, step):
    return {"metric": metric, "value": round(value, 3) if isinstance(value, float) else value, "unit": unit,
            "source": source, "step": f"{STEP}: {step}"}


def cell_of(x, y):
    i = int((x - S.hz.tie[0]) / S.hz.scale[0])
    j = int((S.hz.tie[1] - y) / S.hz.scale[1])
    return (j, i) if 0 <= j < H and 0 <= i < W else None


def area_m2(ring):
    x0, y0 = ring[0]
    pts = [((x - x0) * M_LON, (y - y0) * M_LAT) for x, y in ring]
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:]))) / 2


def main():
    dry, twin = "--dry" in sys.argv, "--twin" in sys.argv
    homes, fuel, wz, pop31, elev = S.homes, S.fuel, S.wz, S.pop31, S.elev
    other_fuel = fuel & ~homes
    near = S.dilate(fuel, A["ember_m"])

    # ============================================================== 1. retrofits
    houses = []
    for f in json.loads((ROOT / "data/raw/features/buildings.geojson").read_text())["features"]:
        g = f["geometry"]
        ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
        a = area_m2(ring)
        if a < A["min_house_m2"]:
            continue
        x, y = sum(p[0] for p in ring[:-1]) / (len(ring) - 1), sum(p[1] for p in ring[:-1]) / (len(ring) - 1)
        c = cell_of(x, y)
        if c and homes[c] and S.cells[c] == 0:      # a building that stays, on a 2031 home cell in the zone
            houses.append((x, y, bool(near[c])))
    first = sum(1 for h in houses if h[2])
    by8 = defaultdict(int)
    for x, y, nr in houses:
        if nr:
            by8[h3.latlng_to_cell(y, x, 8)] += 1
    top8 = sorted(by8, key=lambda c: -by8[c])[:A["read_hexes"]]
    print(f"retrofits: {len(houses):,} homes in the zone in 2031, {first:,} within {A['ember_m']} m of the forest; read {len(top8)} res-8 hexes")

    # ============================================================== 2. detection towers
    target = fuel & wz
    tj, ti = np.nonzero(target)
    tx, ty = lon[ti], lat[tj]
    cand = {}
    for j, i in zip(*np.nonzero(fuel | homes)):   # one candidate per res-7 hex: its highest cell
        c7 = h3.latlng_to_cell(lat[j], lon[i], 7)
        if c7 not in cand or elev[j, i] > elev[cand[c7]]:
            cand[c7] = (j, i)
    left = np.ones(len(tx), bool)
    towers = []
    r = A["view_km"] * 1000
    while left.any():
        best, bc = None, 0
        for j, i in cand.values():
            cov = int((left & (np.hypot((tx - lon[i]) * M_LON, (ty - lat[j]) * M_LAT) <= r)).sum())
            if cov > bc or (cov == bc and best is not None and elev[j, i] > elev[best]):
                best, bc = (j, i), cov
        if not bc:
            break
        j, i = best
        left &= np.hypot((tx - lon[i]) * M_LON, (ty - lat[j]) * M_LAT) > r
        towers.append({"id": f"tower-{len(towers) + 1:02d}", "lon": float(lon[i]), "lat": float(lat[j]), "elev": float(elev[j, i]), "cells": bc})
    print(f"towers: {len(towers)} cover {(~left).sum()} of {len(left)} forest cells in the zone")

    # ============================================================== 3. fuel management along the line
    side_m = homes * ((S.shift(other_fuel, 1, 0) + S.shift(other_fuel, -1, 0)) * S.SIDE_NS
                      + (S.shift(other_fuel, 0, 1) + S.shift(other_fuel, 0, -1)) * S.SIDE_EW)
    line_m = float(side_m.sum())
    strip_ha = line_m * A["strip_m"] / 10_000
    edge_fuel = other_fuel & S.dilate(homes, max(S.SIDE_NS, S.SIDE_EW))      # the forest cells along the line
    bio = n(S.cx["biomass"])
    edge_c_per_ha = float(bio[edge_fuel].mean()) if edge_fuel.any() else 0.0
    removed_t = strip_ha * edge_c_per_ha * A["understory_share"]
    print(f"fuel: {line_m / 1000:.1f} km of edge, {strip_ha:.0f} ha thinned, {removed_t:,.0f} t C removed")

    # ============================================================== 4. firefighting water
    water = S.water
    wj, wi = np.nonzero(water)
    wlon, wlat = lon[wi], lat[wj]
    fj, fi = np.nonzero(side_m > 0)
    by8f = defaultdict(list)
    for j, i in zip(fj, fi):
        by8f[h3.latlng_to_cell(lat[j], lon[i], 8)].append((j, i))
    points = []
    for c8 in sorted(by8f, key=lambda c: -len(by8f[c])):
        pts = by8f[c8]
        mx, my = np.mean([lon[i] for _, i in pts]), np.mean([lat[j] for j, _ in pts])
        d = np.hypot((wlon - mx) * M_LON, (wlat - my) * M_LAT)
        k = int(np.argmin(d))
        if d[k] <= A["reach_m"]:
            p = ("suction point", float(wlon[k]), float(wlat[k]))
        else:      # the front cell nearest the stretch's middle: a buried tank at the homes' side
            c = min(pts, key=lambda q: math.hypot((lon[q[1]] - mx) * M_LON, (lat[q[0]] - my) * M_LAT))
            p = ("tank", float(lon[c[1]]), float(lat[c[0]]))
        points.append({"id": f"fwater-{len(points) + 1:02d}", "kind": p[0], "lon": p[1], "lat": p[2], "cells": len(pts)})
    tank_m3 = A["fire_m3h"] * A["supply_h"]
    ntank = sum(1 for p in points if p["kind"] == "tank")
    print(f"water: {len(points)} points, {len(points) - ntank} suction points, {ntank} tanks of {tank_m3} m³")
    if dry:
        return

    # ============================================================== read it all back
    cl = pangeai.Client()
    hex_sites = [S.hex_feature(c, f"retrofit-{k + 1:02d}", {"homes_first": by8[c]}) for k, c in enumerate(top8)]
    ri = S.read(cl, hex_sites, ["wildfire", "land_cover", "tree_height"], "firesafe: the res-8 hexes with the most homes to retrofit at the forest edge")
    tower_sites = [S.point(t["id"], t["lon"], t["lat"], {"view_km": A["view_km"]}) for t in towers]
    ti_ = S.read(cl, tower_sites, ["elevation", "tree_height", "wildfire", "land_cover", "distance_to:substations"],
                 "firesafe: smoke-camera towers on the highest ground, elevation, trees and distance to power")
    water_sites = [S.point(p["id"], p["lon"], p["lat"], {"kind": p["kind"]}) for p in points]
    wi_ = S.read(cl, water_sites, ["flood_river", "wildfire", "land_cover", "distance_to:waterways"],
                 "firesafe: firefighting water points at the forest edge, flood depth, land cover and distance to water")

    rcids = sorted({c for c, _, _ in ri.values()})
    tcids = sorted({c for c, _, _ in ti_.values()})
    wcids = sorted({c for c, _, _ in wi_.values()})
    # residents PangeAI puts in the wildfire zone in the retrofit hexes (its 2025 population: the 2031 share is ours)
    r_res = sum((((s.get("exposure") or {}).get("wildfire") or {}).get("residents_in_zone") or 0) for _, _, s in ri.values())
    src = [G["hazards"], G["landcover"], G["context"], DESIGN]
    projects = []

    ev = [S.ev(f"tallest trees in {sid}", ri, sid, "tree_height", ("max",), "m") for sid in sorted(ri)[:4]]
    projects.append({
        "id": "resilience-retrofits", "system": "resilience", "also": ["shelters"],
        "name": f"Fire-resistant retrofits for {len(houses):,} homes in the wildfire zone",
        "why": "Most houses lost in a wildfire catch from embers and small flames at the walls, not from the front itself. Every home that stays in the "
               "wildfire zone in 2031 gets ember-proof mesh on its vents, gutter guards, sealed eaves and a 1.5 m strip of gravel round the walls, "
               f"with nothing that burns in it; the {first:,} within {A['ember_m']} m of the forest go first. It is cheap per house and the trees stay. "
               "The new quarters are built to the same standard from the start.",
        "sites": [s["id"] for s in hex_sites], "sites_file": "data/projects/firesafe.geojson",
        "evidence": [e for e in ev if e] + [
            own("homes that stay in the wildfire zone in 2031", len(houses), "homes", [BUILDINGS] + src,
                f"PangeAI building footprints of at least min_house_m2 whose centre lies on a 2031 home cell (design 0) at least half in wildfire:in_zone"),
            own(f"of them within ember_m of the forest, first", first, "homes", [BUILDINGS] + src, "those within ember_m of a forest or shrubland cell"),
            own("cost of the retrofits", len(houses) * A["retrofit_eur"] / 1e6, "M€", [BUILDINGS, "data/projects/firesafe_assumptions.json"], "homes × retrofit_eur"),
            own("cost of the first round", first * A["retrofit_eur"] / 1e6, "M€", [BUILDINGS, "data/projects/firesafe_assumptions.json"], "first homes × retrofit_eur"),
            own("residents in the wildfire zone today (2025) in the hexes read, per PangeAI", r_res, "people", rcids,
                "Σ exposure.wildfire.residents_in_zone over the res-8 hexes with the most first-round homes"),
            own("forest cleared for it", 0, "ha", [DESIGN], "the work is on the houses and the 1.5 m round them"),
        ]})

    ev = [S.ev(f"ground height at {t['id']}", ti_, t["id"], "elevation", ("value", "mean"), "m") for t in towers]
    ev += [S.ev(f"distance from {t['id']} to a substation (its power)", ti_, t["id"], "distance_to:substations", ("km",), "km") for t in towers]
    projects.append({
        "id": "resilience-detection", "system": "resilience", "also": ["shelters", "power"],
        "name": f"{len(towers)} smoke-camera towers over the forests",
        "why": f"A fire found sooner is a smaller fire and a longer warning. Cameras on {A['tower_m']} m towers on the highest ground watch every forest and "
               f"shrubland cell in the wildfire zone within {A['view_km']} km and raise the alarm in about {A['detect_min']} minutes, where a call from the "
               f"public takes about {A['report_min']}. That adds time to the 1 h warning the shelters' routes are planned for "
               "(data/projects/resilience_assumptions.json), and the fire brigade reaches the fire while it is still small.",
        "sites": [t["id"] for t in towers], "sites_file": "data/projects/firesafe.geojson",
        "evidence": [e for e in ev if e] + [
            own("smoke-camera towers", len(towers), "towers", [G["hazards"], G["landcover"], G["context"]],
                "greedy: the highest cell per res-7 hex that sees the most still-unwatched forest cells within view_km, until none is left"),
            own("forest and shrubland cells in the wildfire zone watched", 100 * float((~left).mean()) if len(left) else 0.0, "%", [G["hazards"], G["landcover"]],
                "watched cells / forest or shrubland cells at least half in wildfire:in_zone"),
            own("warning gained", A["report_min"] - A["detect_min"], "min", ["data/projects/firesafe_assumptions.json"], "report_min − detect_min"),
        ]})

    projects.append({
        "id": "resilience-fuel", "system": "resilience", "also": ["green"],
        "name": f"{strip_ha:.0f} ha of forest edge thinned and grazed, not cleared",
        "why": f"Along the sprinkler line the first {A['strip_m']} m of forest is thinned of its undergrowth, dead wood and low branches, and grazed by sheep "
               "and goats in turns through the season, with mown grass between the gardens and the trees. A ground fire there stays low and slow and "
               "cannot climb into the crowns or throw as many embers at the houses. The canopy stays, so the green land, the shade and almost all "
               "of the carbon stay; the carbon in the undergrowth taken out is counted in the table below.",
        "sites": [], "sites_file": "data/projects/firesafe.geojson",
        "evidence": [
            own("forest edge along the homes", line_m / 1000, "km", src, "Σ sides of 2031 home cells in the zone that face a forest cell (as the sprinkler line)"),
            own("forest thinned and grazed", strip_ha, "ha", src + ["data/projects/firesafe_assumptions.json"], "edge × strip_m"),
            own("biomass carbon in the edge forest", edge_c_per_ha, "t C/ha", [G["context"], G["landcover"]], "mean biomass over the forest cells next to 2031 homes in the zone"),
            own("biomass carbon removed with the undergrowth", removed_t, "t C", [G["context"], "data/projects/firesafe_assumptions.json"],
                "ha × t C/ha × understory_share"),
            own("green land lost", 0, "ha", [G["landcover"]], "the canopy is kept: no land changes class"),
            own("grazing animals", strip_ha * A["graze_per_ha"], "sheep or goats", ["data/projects/firesafe_assumptions.json"], "ha × graze_per_ha"),
        ]})

    ev = [S.ev(f"worst-case flood depth at {p['id']}", wi_, p["id"], "flood_river", ("value",), "m") for p in points[:6]]
    projects.append({
        "id": "resilience-firewater", "system": "resilience", "also": [],
        "name": f"Firefighting water within {A['reach_m']} m of the whole forest edge",
        "why": "A fire engine carries a few thousand litres. Every stretch of the forest edge where 2031 homes stand gets firefighting water within "
               f"{A['reach_m']} m: a suction point with a hard standing for the engines at the nearest lake or the Havel where it is that close (the "
               f"sprinkler pumps draw from the same water), or else a buried tank of {tank_m3} m³, {A['fire_m3h']} m³/h for {A['supply_h']} h, "
               "the German fire-water rule for homes (DVGW W 405).",
        "sites": [p["id"] for p in points], "sites_file": "data/projects/firesafe.geojson",
        "evidence": [e for e in ev if e] + [
            own("water points along the forest edge", len(points), "points", src, "one per H3 res-8 hex holding forest edge"),
            own("of them suction points at open water", len(points) - ntank, "points", src, f"nearest open-water cell within reach_m of the stretch's middle"),
            own("of them buried tanks", ntank, "tanks", src, "the rest"),
            own("water in the tanks", ntank * tank_m3, "m³", ["data/projects/firesafe_assumptions.json"], "tanks × fire_m3h × supply_h"),
            own("water points read", len(points), "points", wcids, "read_sites on every point"),
        ]})

    # ============================================================== write
    geo = [dict(f, properties={**f["properties"], "kind": "retrofit hex", "project": "resilience-retrofits"}) for f in hex_sites]
    geo += [S.point(t["id"], t["lon"], t["lat"], {"kind": "smoke-camera tower", "project": "resilience-detection", "view_km": A["view_km"],
                                                   "tower_m": A["tower_m"], "forest_cells": t["cells"]}) for t in towers]
    geo += [S.point(p["id"], p["lon"], p["lat"], {"kind": p["kind"], "project": "resilience-firewater", "edge_cells": p["cells"],
                                                   **({"m3": tank_m3} if p["kind"] == "tank" else {})}) for p in points]
    out = ROOT / "data/projects"
    (out / "firesafe.json").write_text(json.dumps(projects, indent=1, default=float))
    (out / "firesafe.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": geo}))
    (out / "firesafe_assumptions.json").write_text(json.dumps({k: {"value": v, "why": w} for k, (v, w) in ASSUME.items()}, indent=1))
    if twin:
        dest = Path(sys.argv[sys.argv.index("--twin-dir") + 1]) if "--twin-dir" in sys.argv else ROOT / "twin/web/data/potsdam"
        (dest / "firesafe.json").write_text(json.dumps({
            "generated_by": STEP, "view_km": A["view_km"],
            "towers": [{"id": t["id"], "lon": round(t["lon"], 5), "lat": round(t["lat"], 5)} for t in towers],
            "water": [{"id": p["id"], "kind": p["kind"], "lon": round(p["lon"], 5), "lat": round(p["lat"], 5)} for p in points]}, separators=(",", ":")))
        print(f"twin: {dest / 'firesafe.json'}")
    print("firesafe.json:", "; ".join(p["name"] for p in projects))
    print("replay:", " ".join(sorted(rcids + tcids + wcids)))


if __name__ == "__main__":
    main()
