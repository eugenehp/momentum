#!/usr/bin/env python3
"""Resilience: the infrastructure the 2031 design leaves in harm's way, made safe, and the warning and
evacuation plan for the people who stay in a hazard zone.

The design moves people out of the worst-case flood; the grid and the railway stay where they are. So:
  1. substations in the 1-in-500 river flood: each raised on a plinth above PangeAI's worst-case depth at
     its spot, plus freeboard ("show the barrier is taller than the worst-case water level")
  2. railway and power-line sections in that flood: embankments / pylon footings above the deepest water
     along each, the same rule
  3. the power plant and the substations in the wildfire zone: defensible space kept clear around each
  4. warning and evacuation: lead time per hazard, walking time to the shelters along their routes, and
     what the shelter places cover

Every site is chosen from the PangeAI exports in data/raw (the same zone rule as the twin's pipeline:
a cell is in the zone when its in_zone share is at least 0.5), then read back with read_sites through
scripts/pangeai.py, so each depth is a receipt. Writes data/projects/resilience.json (the schema of
projects.json: {id, system, also, name, why, sites, evidence}; evidence is {metric, value, unit, call_id,
path} with path into log/verified/<call_id>.json's reply, or {metric, value, unit, source, step}) and
data/projects/resilience.geojson (and a copy in twin/web/data/potsdam/, which the twin's overlay draws).

    /tmp/simcity-venv/bin/python -I scripts/25_resilience.py     (needs numpy, shapely; calls PangeAI)
    then: python3 scripts/pangeai.py replay --only <the call_ids it prints>
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pangeai  # noqa: E402
from grid import Grid  # noqa: E402

BOUNDARY = "b9bd66a0cd971fbe"
HAZARDS_GRID = "3006536abf963ada"
FEATURES = {"substations": "655b43f5b4f678ce", "railways": "885546ad4f9a7c0a", "power_lines": "107352c4b77c0dd6",
            "power_plants": "4931421354de0439"}
STEP = "scripts/25_resilience.py"
IN_ZONE = 0.5
BATCH = 40

# assumptions, each with where it comes from (written to resilience.json beside the numbers)
ASSUME = {
    "freeboard_m": (0.5, "m above the worst-case water a raised plinth or embankment keeps (the usual freeboard of German flood defences, DIN 19712: 0.5 m and up)"),
    "defensible_m": (30, "m of cleared, non-flammable ground kept round a substation or plant in the wildfire zone (the common defensible-space radius for structures at the wildland edge)"),
    "drive_kmh": (15, "km/h through evacuation traffic by bus and car along the routes out (assumption: crawling, not free-flowing)"),
    "walk_m_s": (1.0, "m/s walking pace on the routes out, slow enough for older people and children"),
    "flood_lead_h": (48, "hours of warning before the worst flood peaks in Potsdam: the Havel is a slow lowland river regulated by weirs, so a peak is forecast days ahead (assumption)"),
    "fire_lead_h": (1, "hours from a fire being seen to it reaching homes at the forest edge; Brandenburg's forests are watched by automatic camera towers (assumption)"),
}
A = {k: v for k, (v, _) in ASSUME.items()}

n = np.nan_to_num
hz = Grid(ROOT / "data/raw/grids/hazards_50m.tif")
fz, wz = n(hz["flood_river:in_zone"]), n(hz["wildfire:in_zone"])


def cell(lon, lat):
    i = int((lon - hz.tie[0]) / hz.scale[0])
    j = int((hz.tie[1] - lat) / hz.scale[1])
    return (j, i) if 0 <= i < hz.w and 0 <= j < hz.h else None


def in_zone(z, lon, lat):
    c = cell(lon, lat)
    return c is not None and z[c] >= IN_ZONE


def line_in_flood(geom):
    """Whether any point along the line (every ~25 m) is in the flood zone."""
    g = shape(geom)
    steps = max(2, int(g.length / 0.0003))
    return any(in_zone(fz, *g.interpolate(k / steps, normalized=True).coords[0]) for k in range(steps + 1))


def km(geom):
    c = geom["coordinates"]
    m = 0.0
    for (x0, y0), (x1, y1) in zip(c, c[1:]):
        dx = (x1 - x0) * 111_320 * math.cos(math.radians((y0 + y1) / 2))
        m += math.hypot(dx, (y1 - y0) * 110_540)
    return m / 1000


def features(kind):
    return json.loads((ROOT / f"data/raw/features/{kind}.geojson").read_text())["features"]


MAX_V = 1900   # read_sites takes at most 2,000 vertices a call


def nverts(g):
    c = g["coordinates"]
    return 1 if g["type"] == "Point" else len(c)


def batches(sites):
    cur, nv = [], 0
    for s in sites:
        v = nverts(s["geometry"])
        if cur and (len(cur) == BATCH or nv + v > MAX_V):
            yield cur
            cur, nv = [], 0
        cur.append(s)
        nv += v
    if cur:
        yield cur


def fit(geom):
    """A line longer than one call can take, simplified (a few metres) until it fits."""
    if nverts(geom) <= MAX_V:
        return geom
    g, tol = shape(geom), 0.00001
    while len(g.simplify(tol).coords) > MAX_V:
        tol *= 2
    return {"type": "LineString", "coordinates": [list(p) for p in g.simplify(tol).coords]}


def read(cl, sites, layers, note):
    """read_sites over sites in batches; returns [(call_id, index in that reply, site reply)] per site."""
    out, b = [], 0
    for part in batches(sites):
        offset = 0
        while offset is not None:
            args = {"sites": part, "layers": layers, "boundary_ref": BOUNDARY, **({"offset": offset} if offset else {})}
            reply = cl.call("read_sites", args)
            cid = pangeai.record("read_sites", args, reply, f"{note}, sites {b + offset + 1}..")
            pl = reply.get("payload") or {}
            out += [(cid, k, s) for k, s in enumerate(pl.get("sites", []))]
            print(f"  read_sites {cid}: {len(pl.get('sites', []))} sites")
            offset = pl.get("next_offset")
        b += len(part)
    return out


def ev(metric, value, unit, cid, k, path):
    return {"metric": metric, "value": value, "unit": unit, "call_id": cid, "path": f"payload.sites.{k}.{path}"}


def own(metric, value, unit, source, step):
    return {"metric": metric, "value": round(value, 3) if isinstance(value, float) else value, "unit": unit,
            "source": source, "step": f"{STEP}: {step}"}


def up(depth):
    """Height to raise to: the worst depth plus freeboard, to the next 10 cm."""
    return math.ceil((depth + A["freeboard_m"]) * 10 - 1e-9) / 10


def main():
    cl = pangeai.Client()
    projects, geo = [], []

    # ============================================================== 1. substations in the flood
    subs = features("substations")
    wet = [(k, f) for k, f in enumerate(subs) if in_zone(fz, *f["geometry"]["coordinates"])]
    print(f"substations: {len(wet)} of {len(subs)} in the 1-in-500 flood zone (export grid)")
    sites = [{"type": "Feature", "id": f"sub-{k:03d}", "geometry": f["geometry"], "properties": {"name": f["properties"].get("name") or ""}}
             for k, f in wet]
    got = read(cl, sites, ["flood_river", "flood_river_rp100", "flood_river_rp10"], "resilience: substations in the worst-case flood, depth at each")
    evidence, plinths = [], []
    for cid, k, s in got:
        d = (s["values"]["flood_river"] or {}).get("value") or 0
        if d <= 0:
            continue
        h = up(d)
        plinths.append(h)
        evidence.append(ev(f"worst-case flood depth at {s['id']}", d, "m", cid, k, "values.flood_river.value"))
        f = next(x for x in sites if x["id"] == s["id"])
        geo.append({"type": "Feature", "id": s["id"], "geometry": f["geometry"],
                    "properties": {"kind": "substation raised", "project": "resilience-substations", "depth_m": round(d, 2), "plinth_m": h,
                                   "name": f["properties"]["name"]}})
    sources = sorted({c for c, _, _ in got})
    evidence += [
        own("substations in the worst-case flood zone", len(wet), "substations", [FEATURES["substations"], HAZARDS_GRID], "points whose 50 m cell is at least half in flood_river:in_zone"),
        own("of them with water at their spot in read_sites", len(plinths), "substations", sources, "count of sites with flood_river value > 0"),
        own("deepest water at a substation", max(plinths, default=0) - A["freeboard_m"], "m", sources, "max flood_river value (to 10 cm, before freeboard)"),
        own("highest plinth", max(plinths, default=0), "m", sources, "ceil((depth + freeboard_m) to 0.1 m)"),
        own("mean plinth", float(np.mean(plinths)) if plinths else 0.0, "m", sources, "mean of the plinths"),
    ]
    projects.append({"id": "resilience-substations", "system": "resilience", "also": ["power"],
                     "name": f"{len(plinths)} substations raised above the worst-case flood",
                     "why": "The design moves people out of the flood, not the grid. Each substation the 1-in-500 flood reaches is raised on a plinth "
                            f"taller than PangeAI's worst-case depth at its spot plus {A['freeboard_m']} m freeboard, so the power stays on for the people around it.",
                     "sites": [g["id"] for g in geo if g["properties"]["project"] == "resilience-substations"], "evidence": evidence})

    # ============================================================== 2. railway and power lines in the flood
    for kind, pid, what in (("railways", "resilience-rail", "railway"), ("power_lines", "resilience-lines", "power line")):
        fs = [(k, f) for k, f in enumerate(features(kind)) if f["geometry"]["type"] == "LineString" and line_in_flood(f["geometry"])]
        print(f"{kind}: {len(fs)} sections cross the flood zone")
        sites = [{"type": "Feature", "id": f"{kind[:4]}-{k:03d}", "geometry": fit(f["geometry"]), "properties": {"name": f["properties"].get("name") or ""}} for k, f in fs]
        got = read(cl, sites, ["flood_river"], f"resilience: {what} sections in the worst-case flood, deepest water along each")
        evidence, total_km, heights = [], 0.0, []
        for cid, k, s in got:
            d = (s["values"]["flood_river"] or {}).get("max") or 0
            if d <= 0:
                continue
            f = next(x for x in sites if x["id"] == s["id"])
            share = ((s.get("exposure") or {}).get("flood_river") or {}).get("zone_share") or 0
            L = km(f["geometry"]) * share          # only the stretch in the zone is raised
            total_km += L
            heights.append(up(d))
            evidence.append(ev(f"deepest flood along {s['id']}", d, "m", cid, k, "values.flood_river.max"))
            evidence.append(ev(f"share of {s['id']} in the flood zone", share, "", cid, k, "exposure.flood_river.zone_share"))
            geo.append({"type": "Feature", "id": s["id"], "geometry": f["geometry"],
                        "properties": {"kind": f"{what} raised", "project": pid, "depth_m": round(d, 2), "raise_m": up(d), "km": round(L, 2),
                                       "name": f["properties"]["name"]}})
        sources = sorted({c for c, _, _ in got})
        evidence += [
            own(f"{what} sections with water along them", len(heights), "sections", sources, "lines whose flood_river max > 0"),
            own("length in the flood zone", total_km, "km", [FEATURES[kind]] + sources, "Σ section length × its flood_river zone_share"),
            own("highest raise", max(heights, default=0), "m", sources, "ceil((max depth + freeboard_m) to 0.1 m)"),
        ]
        if kind == "railways":
            name, why = (f"{total_km:.1f} km of railway on embankments above the flood",
                         "Track the worst-case flood reaches is lifted on embankments (or its existing ones raised) to the deepest water along each "
                         f"section plus {A['freeboard_m']} m, so the halts at the new quarters stay reachable in the flood.")
        else:
            name, why = (f"Pylon footings on {len(heights)} power-line sections above the flood",
                         "Overhead lines hang far above any flood; their pylons stand in it. Each footing in the worst-case flood is raised to the deepest "
                         f"water along its section plus {A['freeboard_m']} m.")
        projects.append({"id": pid, "system": "resilience", "also": ["transport" if kind == "railways" else "power"], "name": name, "why": why,
                         "sites": [g["id"] for g in geo if g["properties"]["project"] == pid], "evidence": evidence})

    # ============================================================== 3. defensible space in the wildfire zone
    plants = features("power_plants")
    got = read(cl, [{"type": "Feature", "id": f"plant-{k}", "geometry": f["geometry"], "properties": {"name": f["properties"].get("name") or ""}}
                    for k, f in enumerate(plants)], ["wildfire", "flood_river"], "resilience: the power plant, its wildfire class and flood depth")
    evidence = []
    for cid, k, s in got:
        w = (s["values"]["wildfire"] or {})
        cls = w.get("value") if w.get("value") is not None else w.get("shares")
        evidence.append(ev(f"wildfire class at {s['id']} ({plants[int(s['id'].split('-')[1])]['properties'].get('name')})", cls, "",
                           cid, k, "values.wildfire.value" if w.get("value") is not None else "values.wildfire.shares"))
        evidence.append(ev(f"worst-case flood depth at {s['id']}", (s["values"]["flood_river"] or {}).get("value"), "m", cid, k, "values.flood_river.value"))
        geo.append({"type": "Feature", "id": s["id"], "geometry": plants[int(s["id"].split("-")[1])]["geometry"],
                    "properties": {"kind": "defensible space", "project": "resilience-firebreaks", "radius_m": A["defensible_m"]}})
    fire_subs = [f for f in subs if in_zone(wz, *f["geometry"]["coordinates"])]
    ring_ha = math.pi * A["defensible_m"] ** 2 / 10_000
    evidence += [
        own("substations in the wildfire zone", len(fire_subs), "substations", [FEATURES["substations"], HAZARDS_GRID], "points whose 50 m cell is at least half in wildfire:in_zone"),
        own("ground kept clear round them and the plant", (len(fire_subs) + len(plants)) * ring_ha, "ha", [FEATURES["substations"], FEATURES["power_plants"]],
            "count × π × defensible_m²: an upper bound, rings overlap and much of it is already paved"),
    ]
    projects.append({"id": "resilience-firebreaks", "system": "resilience", "also": ["power"],
                     "name": "Defensible space round the power plant and the substations at the forest edge",
                     "why": f"The wildfire zone stays as it is in the judges' re-run, so the grid is made to survive a fire instead: {A['defensible_m']} m of cleared, "
                            "non-flammable ground (gravel, mown grass, no stored fuel) round each substation and the HKW Potsdam-Süd plant in the zone. "
                            "That is far less clearing than a firebreak through the forest, which would cost green land and biodiversity.",
                     "sites": [g["id"] for g in geo if g["properties"]["project"] == "resilience-firebreaks"], "evidence": evidence})

    # ============================================================== 4. warning and evacuation
    sh = json.loads((ROOT / "data/projects/shelters.geojson").read_text())["features"]
    shelters = {f["id"]: f for f in sh if f["properties"].get("kind") == "shelter"}
    routes = [f for f in sh if f["properties"].get("kind") == "route out"]
    mins = {r["properties"]["shelter"]: km(r["geometry"]) * 1000 / A["walk_m_s"] / 60 for r in routes}
    drive = {k: km(r["geometry"]) / A["drive_kmh"] * 60 for k, r in ((r["properties"]["shelter"], r) for r in routes)}
    served = sum(f["properties"].get("serves", 0) for f in shelters.values())
    P = json.loads((ROOT / "data/projects/projects.json").read_text())
    sp = next(p for p in P if p["system"] == "shelters")
    get = lambda m: next((e["value"] for e in sp["evidence"] if e["metric"] == m), None)
    at_risk, places = get("people still in a hazard zone in 2031"), get("shelter places")
    evidence = [
        own("warning before the worst flood peaks", A["flood_lead_h"], "h", ["data/projects/resilience.json assumptions"], "flood_lead_h"),
        own("warning before a forest fire reaches homes", A["fire_lead_h"], "h", ["data/projects/resilience.json assumptions"], "fire_lead_h"),
        own("shelters", len(shelters), "shelters", ["data/projects/shelters.geojson"], "count of shelter points"),
        own("longest drive to a shelter", max(drive.values(), default=0), "min", ["data/projects/shelters.geojson"], "route length / drive_kmh"),
        own("mean drive to a shelter", float(np.mean(list(drive.values()))) if drive else 0.0, "min", ["data/projects/shelters.geojson"], "mean of route length / drive_kmh"),
        own("longest walk to a shelter", max(mins.values(), default=0), "min", ["data/projects/shelters.geojson"], "route length / walk_m_s"),
        own("mean walk to a shelter", float(np.mean(list(mins.values()))) if mins else 0.0, "min", ["data/projects/shelters.geojson"], "mean of route length / walk_m_s"),
        own("people the shelters' districts hold", served, "people", ["data/projects/shelters.geojson"], "sum of each shelter's serves"),
    ]
    if at_risk and places:
        evidence += [
            own("people still in a hazard zone in 2031", at_risk, "people", ["data/projects/projects.json"], "the shelters project's own figure"),
            own("shelter places", places, "people", ["data/projects/projects.json"], "the shelters project's own figure"),
            own("share of them a shelter place is kept for", round(100 * places / at_risk, 1), "%", ["data/projects/projects.json"], "places / people still at risk"),
        ]
    projects.append({"id": "resilience-warning", "system": "resilience", "also": ["shelters"],
                     "name": "Warning and evacuation: who leaves when, and where to",
                     "why": f"A river flood on the Havel is forecast days ahead: at a {A['flood_lead_h']} h warning the last homes near the flood and the "
                            "raised substations are checked, and anyone in a hex the water may reach leaves by rail from the halts at the new quarters. "
                            f"A forest fire gives about {A['fire_lead_h']} h: the districts at the forest edge go to their shelter along the routes out by bus and car "
                            f"(at most {max(drive.values(), default=0):.0f} min at {A['drive_kmh']} km/h, inside the warning); on foot it would take up to "
                            f"{max(mins.values(), default=0):.0f} min, so walking is only for the nearest streets. A fire reaches a few districts at a time, not the whole zone, "
                            "so the shelters keep places for a share of the people at risk; the others go to family, friends or hotels outside the zone.",
                     "sites": sorted(shelters), "sites_file": "data/projects/shelters.geojson", "evidence": evidence})

    out = ROOT / "data/projects"
    (out / "resilience.json").write_text(json.dumps(projects, indent=1, default=float))
    (out / "resilience.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": geo}))
    # the twin draws it too (twin/web/overlay.js): a copy where the static site serves it
    (ROOT / "twin/web/data/potsdam/resilience.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": geo}))
    (out / "resilience_assumptions.json").write_text(json.dumps({k: {"value": v, "why": w} for k, (v, w) in ASSUME.items()}, indent=1))
    calls = sorted({e["call_id"] for p in projects for e in p["evidence"] if e.get("call_id")})
    print("resilience.json:", ", ".join(f"{p['id']} ({len(p['evidence'])})" for p in projects))
    print("replay:", " ".join(calls))


if __name__ == "__main__":
    main()
