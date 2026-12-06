#!/usr/bin/env python3
"""The Smart and Sustainable projects of the 2031 design: where each goes, and PangeAI's numbers for it.

Every site is placed from PangeAI exports only (data/raw, receipts in log/calls.jsonl), then judged with
read_sites through scripts/pangeai.py, so each number in data/projects/projects.json is either
  - read from a receipt:  {"metric", "value", "call_id", "path"}  (path into that call's reply), or
  - worked out here:      {"metric", "value", "source": [call_ids / documents], "step": "how"}.

    power      rooftop solar on the new quarters and today's roofs, agrivoltaic parks on the sunniest
               safe farmland, wind turbines where the wind atlas is strongest and homes are 1 km away,
               all sized for the 2041-2060 cooling demand
    transport  a rail halt at each new quarter, on the line it was placed next to
    shade      trees and water in the hexes where the most people live under the least green
    shelters   a shelter on safe ground for each district with people still in a hazard zone, and the
               route out to it along the roads, around the flood
    green      land kept green and carbon against today (check_city)

Writes data/projects/projects.json, data/projects/<system>.geojson (the twin draws these) and PROJECTS.md.

    /tmp/simcity-venv/bin/python -I scripts/23_projects.py      (needs numpy, h3; calls PangeAI)
"""
import heapq
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import h3
import numpy as np
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pangeai  # noqa: E402
from grid import Grid  # noqa: E402

BOUNDARY = "b9bd66a0cd971fbe"
CHECK_CITY = "a1064478d4cc99c9"
HEAT_POINT = "ceb76eb93d0a927a"          # hot_days and cooling_degree_days, 2041-2060
GRIDS = {"hazards": "3006536abf963ada", "landcover": "38180474ecad2fd5", "context": "7c8cc0f11d6ada25",
         "energy": "8226f15d36a4e2ca"}
FEATURES = {"railways": "885546ad4f9a7c0a", "protected_areas": "2328ac5484a4d0f5", "roads": "6864101f07656e1e"}
STEP = "scripts/23_projects.py"

# assumptions, each with where it comes from
ASSUME = {
    "kwh_per_resident": (1500, "kWh a year of household electricity per resident (Destatis/BDEW 2023: about 1,500)"),
    "floor_m2": (40, "m² of floor per resident (scripts/21_design_hex.py: 8 m² footprint over 5 storeys)"),
    "ua_w_per_m2k": (1.0, "W/K of heat gain per m² of floor (envelope plus ventilation, a mid-insulated home)"),
    "cool_w_per_m2": (40, "W/m² peak cooling load of a home on the hottest afternoon (VDI 2078 range 30-50)"),
    "cop": (3.0, "coefficient of performance of a heat pump cooling"),
    "roof_usable": (0.6, "share of a roof that takes panels"),
    "kwp_per_m2": (0.2, "kWp per m² of panel (a 400 W module is 2 m²)"),
    "roof_share_today": (0.3, "share of today's roofs fitted with panels by 2031"),
    "agri_mwp_per_ha": (0.4, "MWp per ha of elevated agrivoltaics, farming goes on under it (Fraunhofer ISE 2022)"),
    "turbine_mw": (5.0, "MW per turbine, 160 m rotor"),
    "rotor_m2": (20106, "m² swept by a 160 m rotor"),
    "turbine_net": (0.25, "share of the wind's power a turbine delivers over a year (Betz 0.59 times losses and the power curve)"),
    "home_setback_m": (1000, "m from turbines to homes (Brandenburg wind setback rule)"),
    "battery_h": (4, "hours of storage to carry the cooling peak into the evening"),
    "canopy_target": (0.3, "tree canopy share in every heat hex (the 3-30-300 rule)"),
    "tree_crown_m2": (50, "m² of crown per street tree once grown"),
    "shelter_share": (0.2, "share of people in a hazard zone a public shelter must hold (the rest go to family or friends)"),
    "m2_per_sheltered": (3.5, "m² per sheltered person (Sphere standard)"),
    "pump_drain_h": (48, "hours a pumping station takes to clear the 1-in-100 flood's water left in its catchment"),
    "pump_eff": (0.7, "wire-to-water efficiency of a large drainage pump"),
    "pump_reach_m": (800, "m round a station its catchment reaches (the flood hexes it drains)"),
    "pump_spacing_m": (1500, "m between stations at least"),
}
A = {k: v[0] for k, v in ASSUME.items()}

n = np.nan_to_num
hz = Grid(ROOT / "data/raw/grids/hazards_50m.tif")
lc = Grid(ROOT / "data/raw/grids/landcover_50m.tif")
cx = Grid(ROOT / "data/raw/grids/context_50m.tif")
en = Grid(ROOT / "data/raw/grids/energy_climate_50m.tif")
H, W = hz.h, hz.w
ha = hz.cell_ha()[:, None] * np.ones((1, W))
inside = np.isfinite(cx["population"])
pop = n(cx["population"])
fz, wz = n(hz["flood_river:in_zone"]) > 0, n(hz["wildfire:in_zone"]) > 0
lon = hz.tie[0] + (np.arange(W) + 0.5) * hz.scale[0]
lat = hz.tie[1] - (np.arange(H) + 0.5) * hz.scale[1]
LON, LAT = np.meshgrid(lon, lat)
M_LON, M_LAT = 111_320 * math.cos(math.radians(52.4)), 111_320

# the design, cell by cell: 0 stays, 1 left for the flood, 2 left for the forest, 3 a new quarter
raw = (ROOT / "data/derived/design_v2_cells.bin").read_bytes()
assert raw[:4] == b"DSG1"
cells = np.frombuffer(raw[44:], np.uint8).reshape(H, W)     # "DSG1", w, h (u32), west, north, dlon, dlat (f64)
design = json.loads((ROOT / "data/projects/design_v2.geojson").read_text())["features"]
quarters = [f for f in design if f["properties"]["kind"] == "new quarter"]
pop31 = np.where(cells == 0, pop, 0.0)           # who still lives where they live today
homes31 = (pop31 > 0.5) | (cells == 3)

# protected areas, as a cell mask
prot = np.zeros((H, W), bool)
for f in json.loads((ROOT / "data/raw/features/protected_areas.geojson").read_text())["features"]:
    g = f["geometry"]
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []
    for p in polys:
        ring = np.array(p[0])
        x0, x1, y0, y1 = ring[:, 0].min(), ring[:, 0].max(), ring[:, 1].min(), ring[:, 1].max()
        sel = (LON >= x0) & (LON <= x1) & (LAT >= y0) & (LAT <= y1)
        if not sel.any():
            continue
        js, is_ = np.nonzero(sel)
        px, py = LON[js, is_], LAT[js, is_]
        ins = np.zeros(len(px), bool)
        xs, ys = ring[:, 0], ring[:, 1]
        for k in range(len(ring) - 1):   # even-odd rule
            c = ((ys[k] > py) != (ys[k + 1] > py)) & (px < (xs[k + 1] - xs[k]) * (py - ys[k]) / (ys[k + 1] - ys[k] + 1e-15) + xs[k])
            ins ^= c
        prot[js[ins], is_[ins]] = True


def dilate(mask, metres):
    """Every cell within `metres` of a True cell."""
    out = mask.copy()
    ri, rj = int(metres / (hz.scale[0] * M_LON)) + 1, int(metres / (hz.scale[1] * M_LAT)) + 1
    for dj in range(-rj, rj + 1):
        for di in range(-ri, ri + 1):
            if (di * hz.scale[0] * M_LON) ** 2 + (dj * hz.scale[1] * M_LAT) ** 2 > metres ** 2:
                continue
            out[max(0, dj):H + min(0, dj), max(0, di):W + min(0, di)] |= mask[max(0, -dj):H - max(0, dj), max(0, -di):W - max(0, di)]
    return out


def hex_feature(c, fid, props):
    ring = [[round(x, 6), round(y, 6)] for y, x in h3.cell_to_boundary(c)]
    return {"type": "Feature", "id": fid, "geometry": {"type": "Polygon", "coordinates": [ring + [ring[0]]]}, "properties": props}


def point(fid, x, y, props):
    return {"type": "Feature", "id": fid, "geometry": {"type": "Point", "coordinates": [round(x, 6), round(y, 6)]}, "properties": props}


def cells_of(res):
    out = defaultdict(list)
    for j in range(H):
        for i in range(W):
            if inside[j, i]:
                out[h3.latlng_to_cell(LAT[j, i], LON[j, i], res)].append((j, i))
    return out


hex8 = cells_of(8)
hex9 = cells_of(9)
hex10 = cells_of(10)
hex7 = cells_of(7)


def nverts(f):
    c = f["geometry"]["coordinates"]
    t = f["geometry"]["type"]
    return 1 if t == "Point" else len(c) if t == "LineString" else sum(len(r) for r in c) if t in ("Polygon", "MultiLineString") \
        else sum(len(r) for p in c for r in p)


def read(sites, layers, note):
    """read_sites through the CLI, in calls of at most 2,000 vertices, page by page; returns [(call_id, reply)]"""
    out, batch, nv = [], [], 0
    for f in list(sites) + [None]:
        if batch and (f is None or nv + nverts(f) > 2000):
            out += read_batch(batch, layers, note)
            batch, nv = [], 0
        if f is not None:
            batch.append(f)
            nv += nverts(f)
    return out


def read_batch(sites, layers, note):
    cl, out, offset = pangeai.Client(), [], 0
    while offset is not None:
        args = {"sites": sites, "layers": layers, "boundary_ref": BOUNDARY, **({"offset": offset} if offset else {})}
        reply = cl.call("read_sites", args)
        cid = pangeai.record("read_sites", args, reply, f"{note}, from site {offset}")
        out.append((cid, reply))
        offset = (reply.get("payload") or {}).get("next_offset")
        print(f"  read_sites {cid}: {note} ({len(reply['payload']['sites'])} sites)")
    return out


def site_index(reads):
    """id -> (call_id, index in that reply's sites, site)"""
    idx = {}
    for cid, r in reads:
        for k, s in enumerate(r["payload"]["sites"]):
            idx[s["id"]] = (cid, k, s)
    return idx


def ev(metric, idx, sid, path, unit=""):
    """A number read straight from a receipt, with its path in the reply."""
    cid, k, s = idx[sid]
    parts = path.split(".")
    if parts[-1] in ("mean", "value", "max"):   # points give a value, areas a mean, lines a max: take what is there
        stats = (s.get("values") or {}).get(parts[-2]) or {}
        parts[-1] = next((x for x in (parts[-1], "value", "mean", "max") if stats.get(x) is not None), parts[-1])
        path = ".".join(parts)
    v = s
    for p in parts:
        v = v[p]
    if parts[-1] == "mean":
        st = s["values"][parts[-2]]
        assert st.get("min") is None or st["min"] - 1e-9 <= v <= st["max"] + 1e-9, f"{sid} {path}: mean {v} outside [{st['min']}, {st['max']}]"
    return {"metric": metric, "value": v, "unit": unit, "call_id": cid, "path": f"payload.sites.{k}.{path}"}


def own(metric, value, unit, source, step):
    return {"metric": metric, "value": round(value, 3) if isinstance(value, float) else value, "unit": unit,
            "source": source, "step": f"{STEP}: {step}"}


def val(s, layer, stat="mean"):
    v = (s.get("values") or {}).get(layer) or {}
    return v.get(stat) if v.get(stat) is not None else v.get("value")


# ------------------------------------------------------------------ demand: sized for the hottest years
heat = json.loads((ROOT / f"log/verified/{HEAT_POINT}.json").read_text())["reply"]["payload"]["sites"][0]["values"]
CDD, HOT = heat["cooling_degree_days"]["value"], heat["hot_days"]["value"]
RESIDENTS = 203777
cool_kwh = A["floor_m2"] * A["ua_w_per_m2k"] * CDD * 24 / 1000 / A["cop"]          # electric, per resident a year
demand_gwh = RESIDENTS * (A["kwh_per_resident"] + cool_kwh) / 1e6
peak_cool_mw = RESIDENTS * A["floor_m2"] * A["cool_w_per_m2"] / A["cop"] / 1e6

projects, geo = [], defaultdict(list)
NOTES = [
    {"what": "read_sites polygon mean of biomass, population and built_surface",
     "finding": "comes back larger than the max the same reply gives (for example quarter-01 biomass: mean 352, max 25.2 Mg C/ha, "
                "receipt 2d8ba05422b44b40); 67 of 67 such reads, while the means of the other layers stay within min and max",
     "what we do": "never cite those means; sum the layer from our export_grid (receipt 7c8cc0f11d6ada25) instead, and cite "
                   "read_sites only for min/max, shares and the residents in each zone"},
    {"what": "street heat", "finding": "not live yet; hot days and cooling degree days are a 28 km grid",
     "what we do": "heat says how hot the city gets (sizing power and cooling); where it lands is placed by greenness, canopy "
                   "and people at 10-250 m"},
    {"what": "travel time", "finding": "not live yet", "what we do": "transport is placed by residents and rail distance only"},
]


def project(pid, system, name, why, evidence, sites=(), also=()):
    projects.append({"id": pid, "system": system, "also": list(also), "name": name, "why": why,
                     "sites": [s["id"] for s in sites], "evidence": evidence})
    for s in sites:
        s = json.loads(json.dumps(s))
        s["properties"].update({"project": pid, "system": system, "name": name})
        geo[system].append(s)


def main():
    # ============================================================== POWER
    print("power")
    # agrivoltaic parks: res-9 hexes (10.5 ha) of safe farmland the quarters left, sunniest first
    crop = n(lc["land_cover:cropland"]) > 0.5
    ok = crop & ~fz & ~wz & ~prot & (cells == 0) & inside
    pv = n(en["solar_pvout"])
    parks = []
    for c, cl in hex9.items():
        if len(cl) < 50:             # the boundary clips it
            continue
        share = sum(ok[j, i] for j, i in cl) / len(cl)
        if share >= 0.8:
            parks.append((np.mean([pv[j, i] for j, i in cl]), c, share))
    parks.sort(reverse=True)
    parks = parks[:8]
    park_sites = [hex_feature(c, f"agripv-{k + 1:02d}", {"kind": "agrivoltaic park"}) for k, (_, c, _) in enumerate(parks)]
    # wind: strongest wind power, 1 km from every 2031 home, not protected, not flooded, not water
    far = ~dilate(homes31, A["home_setback_m"])
    water = n(lc["land_cover:water"]) > 0.5
    wp = n(en["wind_power_100m"])
    cand = far & ~prot & ~fz & ~water & inside & (cells == 0)
    order = np.argsort(-np.where(cand, wp, -1), axis=None)
    turbines = []
    for k in order:
        j, i = divmod(int(k), W)
        if not cand[j, i] or len(turbines) == 4:
            break
        if all(math.hypot((LON[j, i] - x) * M_LON, (LAT[j, i] - y) * M_LAT) > 600 for x, y in turbines):
            turbines.append((LON[j, i], LAT[j, i]))
    wind_sites = [point(f"wind-{k + 1:02d}", x, y, {"kind": "wind turbine"}) for k, (x, y) in enumerate(turbines)]
    energy_layers = ["solar_pvout", "solar_ghi", "wind_speed_100m", "wind_power_100m", "flood_river", "wildfire",
                     "land_cover", "distance_to:substations", "distance_to:power_lines", "distance_to:protected_areas"]
    er = read(park_sites + wind_sites, energy_layers, "power sites: agrivoltaic parks and wind turbines")
    ei = site_index(er)
    # the quarters' roofs: their part of the design ref (ids quarter-01..14 are the last 14 of 179)
    qsites = [{"type": "Feature", "id": q["properties"]["id"], "geometry": q["geometry"],
               "properties": {"residents": q["properties"]["residents"], "built_m2": q["properties"]["built_m2"]}} for q in quarters]
    qr = read(qsites, ["solar_pvout", "land_cover", "biomass", "greenness", "tree_height", "distance_to:railways",
                   "flood_river", "wildfire"], "new quarters: roofs, land and rail")
    qi = site_index(qr)

    roof_m2 = sum(f["properties"]["built_m2"] for f in quarters)
    q_kwp = roof_m2 * A["roof_usable"] * A["kwp_per_m2"]
    q_pv = float(np.mean([val(qi[f["properties"]["id"]][2], "solar_pvout") for f in quarters]))
    q_gwh = q_kwp * q_pv * 365 / 1e6
    built_today = float((n(cx["built_surface"]) * ha * (cells == 0)).sum())     # m²/ha times ha
    t_kwp = built_today * A["roof_share_today"] * A["roof_usable"] * A["kwp_per_m2"]
    t_gwh = t_kwp * float(np.mean(pv[inside & (cells == 0) & (pop > 0)])) * 365 / 1e6
    park_area = [h3.cell_area(c, "km^2") * 100 for _, c, _ in parks]
    p_mwp = sum(a * A["agri_mwp_per_ha"] for a in park_area)
    p_gwh = sum(a * A["agri_mwp_per_ha"] * 1000 * val(ei[s["id"]][2], "solar_pvout") * 365 / 1e6 for a, s in zip(park_area, park_sites))
    w_gwh = sum(val(ei[s["id"]][2], "wind_power_100m") * A["rotor_m2"] * A["turbine_net"] * 8760 / 1e9 for s in wind_sites)
    supply = q_gwh + t_gwh + p_gwh + w_gwh
    pv_mw = (q_kwp + t_kwp) / 1000 + p_mwp
    batt_mwh = peak_cool_mw * A["battery_h"]

    heat_ev = [{"metric": "cooling degree days a year, 2041-2060", "value": CDD, "unit": "°C·days", "call_id": HEAT_POINT,
                "path": "payload.sites.0.values.cooling_degree_days.value"},
               {"metric": "days a year above 35 °C, 2041-2060", "value": HOT, "unit": "days", "call_id": HEAT_POINT,
                "path": "payload.sites.0.values.hot_days.value"}]
    project("power-demand", "power", "Demand, sized for the hottest years",
            "Everyone's household power plus cooling in the 2041-2060 heat, the peak met by heat pumps at COP 3.",
            heat_ev + [
                own("residents to supply", RESIDENTS, "people", [CHECK_CITY], "population_2025 of check_city"),
                own("cooling electricity per resident", cool_kwh, "kWh a year", [HEAT_POINT],
                    "floor_m2 × ua_w_per_m2k × CDD × 24 h / 1000 / cop"),
                own("demand a year", demand_gwh, "GWh", [CHECK_CITY, HEAT_POINT],
                    "residents × (kwh_per_resident + cooling per resident) / 1e6"),
                own("peak cooling load", peak_cool_mw, "MW electric", [CHECK_CITY],
                    "residents × floor_m2 × cool_w_per_m2 / cop / 1e6"),
            ])
    project("power-roofs-quarters", "power", f"Solar roofs on the {len(quarters)} new quarters",
            "Every roof of the new quarters carries panels; the quarters sit on farmland where the solar atlas gives "
            f"{q_pv:.2f} kWh/kWp a day.",
            [ev(f"solar yield at {f['properties']['id']}", qi, f["properties"]["id"], "values.solar_pvout.mean", "kWh/kWp/day")
             for f in quarters[:5]] + [
                own("roof area of the quarters", roof_m2, "m²", ["data/projects/design_v2.geojson"], "sum of built_m2 of the new quarters"),
                own("panels", q_kwp / 1000, "MWp", ["data/projects/design_v2.geojson"], "roof × roof_usable × kwp_per_m2"),
                own("power a year", q_gwh, "GWh", [r[0] for r in qr], "MWp × mean solar_pvout of the quarters × 365"),
            ], sites=[q for q in quarters], also=["sustainable"])
    project("power-roofs-today", "power", "Solar on 30 % of today's roofs",
            "Retrofit on the city that stays: today's built surface from GHSL.",
            [own("built surface of the staying city", built_today, "m²", [GRIDS["context"]], "sum of built_surface (m²/ha) × cell ha over staying cells"),
             own("panels", t_kwp / 1000, "MWp", [GRIDS["context"]], "built × roof_share_today × roof_usable × kwp_per_m2"),
             own("power a year", t_gwh, "GWh", [GRIDS["context"], GRIDS["energy"]], "MWp × mean solar_pvout where people live × 365")],
            also=["sustainable"])
    project("power-agrivoltaics", "power", "Agrivoltaic parks on the sunniest safe farmland",
            "Res-9 hexes (10.5 ha) that are at least 80 % cropland, outside both hazard zones and protected areas, ranked by the "
            "solar atlas; panels stand on stilts, so the land stays farmed and green.",
            [x for s in park_sites for x in (
                ev(f"solar yield at {s['id']}", ei, s["id"], "values.solar_pvout.mean", "kWh/kWp/day"),
                ev(f"river flood residents in zone at {s['id']}", ei, s["id"], "exposure.flood_river.residents_in_zone"),
                ev(f"distance to a substation from {s['id']}", ei, s["id"], "values.distance_to:substations.km", "km"))] + [
                own("panels", p_mwp, "MWp", [r[0] for r in er], "hex area (ha) × agri_mwp_per_ha"),
                own("power a year", p_gwh, "GWh", [r[0] for r in er], "MWp × 1000 × solar_pvout × 365 / 1e6 per park")],
            sites=park_sites, also=["sustainable"])
    project("power-wind", "power", f"{len(wind_sites)} wind turbines where the wind atlas is strongest",
            "Cells with the most wind power at 100 m that are at least 1 km from every 2031 home, outside protected "
            "areas, water and the flood.",
            [x for s in wind_sites for x in (
                ev(f"wind power at {s['id']}", ei, s["id"], "values.wind_power_100m.value", "W/m²"),
                ev(f"wind speed at {s['id']}", ei, s["id"], "values.wind_speed_100m.value", "m/s"),
                ev(f"distance to protected areas from {s['id']}", ei, s["id"], "values.distance_to:protected_areas.km", "km"))] + [
                own("turbines", len(wind_sites) * A["turbine_mw"], "MW", ["data/projects/assumptions.json"], "count × turbine_mw"),
                own("power a year", w_gwh, "GWh", [r[0] for r in er], "Σ wind_power_100m × rotor_m2 × turbine_net × 8760 h / 1e9")],
            sites=wind_sites, also=["sustainable"])
    project("power-balance", "power", "The balance, and storage for the hot evenings",
            "Local supply against the year's demand; solar meets the cooling peak in the afternoon, the batteries carry "
            "it after sunset, and the grid links take the rest.",
            [own("local supply a year", supply, "GWh", [r[0] for r in er + qr], "roofs + agrivoltaics + wind"),
             own("demand a year", demand_gwh, "GWh", [HEAT_POINT, CHECK_CITY], "see power-demand"),
             own("share of demand made in the city", supply / demand_gwh, "", [r[0] for r in er + qr] + [HEAT_POINT], "supply / demand"),
             own("solar capacity against the cooling peak", pv_mw / peak_cool_mw, "×", [GRIDS["context"], "data/projects/design_v2.geojson", CHECK_CITY], "solar MWp / peak cooling MW"),
             own("batteries", batt_mwh, "MWh", [CHECK_CITY], "peak cooling MW × battery_h")])

    # ============================================================== TRANSPORT
    print("transport")
    rails = []
    for f in json.loads((ROOT / "data/raw/features/railways.geojson").read_text())["features"]:
        g = f["geometry"]
        lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"] if g["type"] == "MultiLineString" else []
        for ln in lines:
            rails.extend(ln)
    rails = np.array(rails)
    halts = []
    for q in quarters:
        ring = np.array(q["geometry"]["coordinates"][0] if q["geometry"]["type"] == "Polygon" else q["geometry"]["coordinates"][0][0])
        cxq, cyq = ring[:, 0].mean(), ring[:, 1].mean()
        d = np.hypot((rails[:, 0] - cxq) * M_LON, (rails[:, 1] - cyq) * M_LAT)
        x, y = rails[int(d.argmin())]
        halts.append(point(f"halt-{q['properties']['id'][-2:]}", x, y,
                           {"kind": "rail halt", "quarter": q["properties"]["id"], "residents": 0}))
    tr = read(halts, ["distance_to:railways", "flood_river", "wildfire", "population", "slope"], "rail halts at the new quarters")
    ti = site_index(tr)
    q_res = {q["properties"]["id"]: q["properties"]["residents"] for q in quarters}
    project("transport-halts", "transport", "A rail halt at every new quarter",
            "The quarters were placed on farmland next to the railways; each gets a halt on the nearest line, so the "
            f"{sum(q_res.values()):,.0f} people who move there live a short walk from a train.",
            [x for h in halts for x in (
                ev(f"distance from {h['id']} to the railway", ti, h["id"], "values.distance_to:railways.km", "km"),
                ev(f"river flood residents in zone at {h['id']}", ti, h["id"], "exposure.flood_river.residents_in_zone"))] +
            [ev(f"rail distance from {q['properties']['id']}", qi, q["properties"]["id"], "values.distance_to:railways.km", "km") for q in quarters] +
            [own("residents with a halt in their quarter", sum(q_res.values()), "people", ["data/projects/design_v2.geojson"], "sum of residents of the new quarters")],
            sites=halts)

    # ============================================================== SHADE
    print("shade")
    green = n(cx["greenness"])
    th = n(cx["tree_height"])
    trees = n(lc["land_cover:tree cover"])
    cand = []
    for c, cl in hex8.items():
        if len(cl) < 200:
            continue
        people = sum(pop31[j, i] for j, i in cl)
        if people < 500:
            continue
        g = np.mean([green[j, i] for j, i in cl])
        canopy = np.mean([trees[j, i] for j, i in cl])
        cand.append((people * (1 - g) * (1 - canopy), c, people, g, canopy))
    cand.sort(reverse=True)
    shade_sites = [hex_feature(c, f"shade-{k + 1:02d}", {"kind": "trees and water"}) for k, (_, c, *_) in enumerate(cand[:12])]
    sr = read(shade_sites, ["population", "built_surface", "greenness", "tree_height", "land_cover", "hot_days",
                            "cooling_degree_days", "flood_river", "wildfire"], "heat hexes: most people under the least green")
    si = site_index(sr)
    plant = 0
    for s in shade_sites:
        site = si[s["id"]][2]
        area_m2 = site.get("area_m2") or h3.cell_area(h3.latlng_to_cell(s["geometry"]["coordinates"][0][0][1], s["geometry"]["coordinates"][0][0][0], 8), "m^2")
        canopy = ((site["values"].get("land_cover") or {}).get("shares") or {}).get("tree cover") or 0
        need = max(0.0, A["canopy_target"] - canopy) * area_m2 / A["tree_crown_m2"]
        plant += need
    project("shade-trees-water", "shade", "Trees and water where the heat lands",
            "The 12 res-8 hexes with the most 2031 residents under the least green and canopy (greenness and land "
            "cover at 10-250 m: street heat itself is not live yet, and hot days are a 28 km grid, so they say how hot, "
            "not where). Each is planted up to 30 % canopy, with a pond or fountain square in each.",
            [x for s in shade_sites[:6] for x in (
                ev(f"greenness at {s['id']}", si, s["id"], "values.greenness.mean", "NDVI"),
                ev(f"tree height at {s['id']}", si, s["id"], "values.tree_height.mean", "m"),
                ev(f"land cover at {s['id']}", si, s["id"], "values.land_cover.shares"))] +
            heat_ev + [own("street trees to plant", round(plant), "trees", [r[0] for r in sr],
                           "Σ max(0, canopy_target - tree cover share) × area / tree_crown_m2"),
                       own("residents in the shaded hexes", float(sum(c[2] for c in cand[:12])), "people", [GRIDS["context"]],
                           "2031 residents (population of staying cells) in the 12 hexes")],
            sites=shade_sites)

    # ============================================================== SHELTERS
    print("shelters")
    risk = pop31 * (wz | fz)
    safe = ~fz & ~wz & ~water & inside & (n(cx["slope"]) < 5)
    built = n(cx["built_surface"])
    shelters, at_risk = [], []
    for c, cl in hex7.items():
        people = sum(risk[j, i] for j, i in cl)
        if people < 1000:
            continue
        w = np.array([risk[j, i] for j, i in cl])
        cy = float(np.dot(w, [LAT[j, i] for j, i in cl]) / w.sum())
        cxx = float(np.dot(w, [LON[j, i] for j, i in cl]) / w.sum())
        # the safe cell with the most built surface (an existing large building), nearest the people
        js, is_ = np.nonzero(safe & (built > 0))
        d = np.hypot((LON[js, is_] - cxx) * M_LON, (LAT[js, is_] - cy) * M_LAT)
        score = built[js, is_] / (1 + (d / 500) ** 2)
        k = int(np.argmax(score))
        shelters.append(point(f"shelter-{len(shelters) + 1:02d}", LON[js[k], is_[k]], LAT[js[k], is_[k]],
                              {"kind": "shelter", "serves": round(people)}))
        at_risk.append((cxx, cy, people))
    # routes: shortest road path from the people to their shelter, never through a flooded cell, wildfire
    # cells cost three times their length
    near_flood = dilate(fz, 100)    # JRC's flood is a 90 m grid: keep a cell's width off it
    G = defaultdict(list)
    node = lambda x, y: (round(x, 6), round(y, 6))

    def cell_at(x, y):
        i, j = int((x - hz.tie[0]) / hz.scale[0]), int((hz.tie[1] - y) / hz.scale[1])
        return (j, i) if 0 <= i < W and 0 <= j < H else None
    for f in json.loads((ROOT / "data/raw/features/roads.geojson").read_text())["features"]:
        g = f["geometry"]
        lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"] if g["type"] == "MultiLineString" else []
        for ln in lines:
            for a, b in zip(ln, ln[1:]):
                seg = math.hypot((a[0] - b[0]) * M_LON, (a[1] - b[1]) * M_LAT)
                pts = [cell_at(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in np.linspace(0, 1, max(2, int(seg / 20) + 1))]
                if any(p is None or near_flood[p] for p in pts):
                    continue
                ce = pts[len(pts) // 2]
                L = math.hypot((a[0] - b[0]) * M_LON, (a[1] - b[1]) * M_LAT) * (3 if wz[ce] else 1)
                G[node(*a)].append((node(*b), L))
                G[node(*b)].append((node(*a), L))
    # snap only onto the main network: a fragment cut off by the flood leads nowhere
    comp, best = {}, set()
    for s0 in G:
        if s0 in comp:
            continue
        seen, stack = {s0}, [s0]
        while stack:
            u = stack.pop()
            for v, _ in G[u]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        for u in seen:
            comp[u] = s0
        if len(seen) > len(best):
            best = seen
    nodes = np.array(list(best))

    def nearest(x, y):
        d = np.hypot((nodes[:, 0] - x) * M_LON, (nodes[:, 1] - y) * M_LAT)
        return tuple(nodes[int(d.argmin())])

    routes = []
    for s, (x, y, people) in zip(shelters, at_risk):
        a, b = nearest(x, y), nearest(*s["geometry"]["coordinates"])
        dist, prev, pq = {a: 0.0}, {}, [(0.0, a)]
        while pq:
            d0, u = heapq.heappop(pq)
            if u == b:
                break
            if d0 > dist.get(u, 1e18):
                continue
            for v, L in G[u]:
                if d0 + L < dist.get(v, 1e18):
                    dist[v], prev[v] = d0 + L, u
                    heapq.heappush(pq, (d0 + L, v))
        if b not in dist:
            continue
        path, u = [b], b
        while u != a:
            u = prev[u]
            path.append(u)
        path = path[::-1]
        if len(path) < 2:
            path = [a, (a[0] + 1e-5, a[1])]
        tol = 0.0
        line = shapely.LineString(path)
        while len(line.coords) > 400:   # fewer vertices, at most a few metres off the road
            tol = tol * 2 or 1e-5
            line = shapely.LineString(path).simplify(tol)
        path = [tuple(round(v, 6) for v in c) for c in line.coords]
        routes.append({"type": "Feature", "id": s["id"].replace("shelter", "route"),
                       "geometry": {"type": "LineString", "coordinates": [list(p) for p in path]},
                       "properties": {"kind": "route out", "shelter": s["id"]}})
    hr = read(shelters, ["flood_river", "flood_river_rp100", "wildfire", "slope", "elevation", "population",
                         "distance_to:waterways", "distance_to:substations"], "shelters on safe ground")
    hi = site_index(hr)
    rr = read(routes, ["flood_river", "wildfire", "slope"], "routes out to the shelters")
    ri = site_index(rr)
    need = sum(p for *_, p in at_risk)
    project("shelters", "shelters", f"{len(shelters)} shelters on safe ground, with routes out",
            "One per res-7 district with 1,000 or more people still in a hazard zone in 2031 (mostly homes that stay "
            "near forest): the largest existing building outside both zones on flat ground, nearest those people. "
            "Each route follows the roads and never crosses the 1-in-500 flood.",
            [x for s in shelters for x in (
                ev(f"river flood depth at {s['id']}", hi, s["id"], "values.flood_river.value", "m"),
                ev(f"wildfire zone share at {s['id']}", hi, s["id"], "exposure.wildfire.zone_share"),
                ev(f"slope at {s['id']}", hi, s["id"], "values.slope.value", "°"))] +
            [ev(f"deepest river flood along {r['id']}", ri, r["id"], "values.flood_river.max", "m") for r in routes] +
            [own("people still in a hazard zone in 2031", need, "people", [GRIDS["hazards"], GRIDS["context"], "data/derived/design_v2_cells.bin"],
                 "population of staying cells in the flood or wildfire zone, districts of 1,000 or more"),
             own("shelter places", need * A["shelter_share"], "people", [GRIDS["hazards"], GRIDS["context"], "data/projects/assumptions.json"], "people at risk × shelter_share"),
             own("shelter floor", need * A["shelter_share"] * A["m2_per_sheltered"], "m²", [GRIDS["hazards"], GRIDS["context"], "data/projects/assumptions.json"], "places × m2_per_sheltered")],
            sites=shelters + routes)

    # ============================================================== GREEN
    print("green")
    gfe = json.loads((ROOT / "data/projects/design_v2_green.geojson").read_text())["features"]
    gsites = []
    for f in gfe:   # in parts small enough to send
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        chunk, nv, k = [], 0, 0
        for p in polys:
            sp = shapely.Polygon(p[0], p[1:])
            tol = 0.0
            while sum(len(r) for r in [sp.exterior.coords, *[i.coords for i in sp.interiors]]) > 1800:
                tol = tol * 2 or 2e-5          # ~1.5 m, doubled until it fits a call
                sp = shapely.Polygon(p[0], p[1:]).simplify(tol, preserve_topology=True)
            p = [list(sp.exterior.coords), *[list(i.coords) for i in sp.interiors]]
            v = sum(len(r) for r in p)
            if chunk and nv + v > 1800:
                k += 1
                gsites.append({"type": "Feature", "id": f"{f['id']}-{k:02d}", "geometry": {"type": "MultiPolygon", "coordinates": chunk},
                               "properties": {"kind": f["properties"]["kind"]}})
                chunk, nv = [], 0
            chunk.append([[[round(x, 5), round(y, 5)] for x, y in r] for r in p])
            nv += v
            if False:
                k += 1
                gsites.append({"type": "Feature", "id": f"{f['id']}-{k:02d}", "geometry": {"type": "MultiPolygon", "coordinates": chunk},
                               "properties": {"kind": f["properties"]["kind"]}})
                chunk, nv = [], 0
        if chunk:
            k += 1
            gsites.append({"type": "Feature", "id": f"{f['id']}-{k:02d}", "geometry": {"type": "MultiPolygon", "coordinates": chunk},
                           "properties": {"kind": f["properties"]["kind"]}})
    gr, batch, nv = [], [], 0
    def nverts(f):
        return sum(len(r) for p in f["geometry"]["coordinates"] for r in p)
    for f in gsites + [None]:          # calls of at most 2,000 vertices
        if batch and (f is None or nv + nverts(f) > 2000):
            gr += read(batch, ["land_cover", "biomass", "greenness", "built_surface", "population"],
                       f"land given back to wetland and forest, {batch[0]['id']}..{batch[-1]['id']}")
            batch, nv = [], 0
        if f is not None:
            batch.append(f)
            nv += nverts(f)
    gi = site_index(gr)
    cc = json.loads((ROOT / f"log/verified/{CHECK_CITY}.json").read_text())["reply"]["payload"]["land_today"]
    GREEN = {"tree cover", "shrubland", "grassland", "cropland", "wetland", "mangroves", "moss and lichen"}

    def green_ha(s):
        sh = (s["values"].get("land_cover") or {}).get("shares") or {}
        return s["area_m2"] / 1e4 * sum(v or 0 for k, v in sh.items() if k in GREEN)

    q_green = sum(green_ha(qi[q["properties"]["id"]][2]) for q in quarters)
    # biomass from our export (read_sites' polygon mean of biomass, population and built surface comes back
    # above its own max, see NOTES), summed over the quarters' cells
    q_carbon = float((n(cx["biomass"]) * ha * (cells == 3)).sum())
    q_built_share = sum(q["properties"]["built_m2"] for q in quarters) / sum(qi[q["properties"]["id"]][2]["area_m2"] for q in quarters)
    def sealed_ha(s):   # built-up and bare today: unsealed and planted in 2031 (water stays water)
        sh = (s["values"].get("land_cover") or {}).get("shares") or {}
        return s["area_m2"] / 1e4 * ((sh.get("built-up") or 0) + (sh.get("bare") or 0))
    back_ha = sum(sealed_ha(gi[s["id"]][2]) for s in gsites)
    lost = q_green * q_built_share                                                              # only the footprint is sealed
    after = cc["green_ha"] - lost + back_ha
    carbon_lost = q_carbon * q_built_share
    project("green-land", "green", "Land kept green and carbon-rich",
            "The quarters seal only their footprint; the flood plain given back becomes wetland and the forest plots "
            "forest, so green land grows against today; the parks keep farming under the panels.",
            [{"metric": "green land today", "value": cc["green_ha"], "unit": "ha", "call_id": CHECK_CITY, "path": "payload.land_today.green_ha"},
             {"metric": "biomass carbon today", "value": cc["biomass_carbon_t"], "unit": "t C", "call_id": CHECK_CITY, "path": "payload.land_today.biomass_carbon_t"}] +
            [ev(f"highest biomass in {q['properties']['id']}", qi, q["properties"]["id"], "values.biomass.max", "t C/ha") for q in quarters[:4]] +
            [own("biomass carbon on the quarters' land today", q_carbon, "t C", [GRIDS["context"], "data/derived/design_v2_cells.bin"],
                 "Σ biomass (Mg C/ha) × cell ha over the quarters' cells")] +
            [ev(f"land cover at {s['id']}", gi, s["id"], "values.land_cover.shares") for s in gsites[:3]] +
            [own("green land the quarters seal", lost, "ha", [r[0] for r in qr], "green share of the quarters × built_m2 / area"),
             own("built-up land given back to green", back_ha, "ha", [r[0] for r in gr], "Σ area × (built-up + bare) land cover share"),
             own("green land in 2031", after, "ha", [CHECK_CITY] + [r[0] for r in qr + gr], "today − sealed + given back"),
             own("green land change", after - cc["green_ha"], "ha", [CHECK_CITY] + [r[0] for r in qr + gr], "2031 − today"),
             own("biomass carbon sealed by the quarters", carbon_lost, "t C", [GRIDS["context"]] + [r[0] for r in qr], "quarters' biomass carbon × built share"),
             own("biomass carbon in 2031, before regrowth", cc["biomass_carbon_t"] - carbon_lost, "t C", [CHECK_CITY], "today − sealed")],
            sites=gsites, also=["sustainable"])

    # ============================================================== PUMPS
    print("pumps")
    # Drainage pumping stations on dry ground at the edge of the 1-in-500 flood, where it borders what
    # stays in 2031 (homes, substations, railway). They cannot hold a river back at its peak; they lift
    # the water the flood leaves behind (in hollows, behind the canals' flood gates) back into the river.
    d100 = n(hz["flood_river_rp100"]) * fz
    d500 = n(hz["flood_river"]) * fz
    subs = json.loads((ROOT / "data/raw/features/substations.geojson").read_text())["features"]
    sub_pts = np.array([f["geometry"]["coordinates"] if f["geometry"]["type"] == "Point" else
                        np.mean(np.array(f["geometry"]["coordinates"][0]), axis=0) for f in subs
                        if f["geometry"]["type"] in ("Point", "Polygon")])
    h_flood = {c: any(fz[j, i] for j, i in cl) for c, cl in hex10.items()}
    assets = []
    for c, cl in hex10.items():
        if h_flood[c] or any(wz[j, i] for j, i in cl) or not any(h_flood.get(x) for x in h3.grid_disk(c, 1) if x != c):
            continue          # a station hex: dry, out of the wildfire zone, next to the flood
        la, lo = h3.cell_to_latlng(c)
        near = (np.abs(LON - lo) * M_LON < 500) & (np.abs(LAT - la) * M_LAT < 500)
        people = float(pop31[near].sum())
        quarter_near = float((cells[near] == 3).sum())
        nsub = int(((np.abs(sub_pts[:, 0] - lo) * M_LON < 500) & (np.abs(sub_pts[:, 1] - la) * M_LAT < 500)).sum()) if len(sub_pts) else 0
        score = people + 200 * quarter_near + 500 * nsub
        if score > 0:
            assets.append((score, c, people, nsub))
    assets.sort(key=lambda t: (-t[0], t[1]))
    stations = []
    for score, c, people, nsub in assets:
        la, lo = h3.cell_to_latlng(c)
        if all(math.hypot((lo - s0[1]) * M_LON, (la - s0[0]) * M_LAT) > A["pump_spacing_m"] for s0, *_ in stations):
            stations.append(((la, lo), c, people, nsub))
        if len(stations) == 12:
            break
    k_ring = int(A["pump_reach_m"] / 115) + 1        # res-10 hexes are ~115 m apart, centre to centre
    pump_sites, pump_rows, taken = [], [], set()
    for (la, lo), c, people, nsub in stations:
        catch = [x for x in h3.grid_disk(c, k_ring) if h_flood.get(x) and x not in taken]
        taken.update(catch)
        cl = [jc for x in catch for jc in hex10[x]]
        v100 = float(sum(d100[j, i] * ha[j, i] * 1e4 for j, i in cl))
        head = float(max((d500[j, i] for j, i in cl), default=0)) + 1.0
        q = v100 / (A["pump_drain_h"] * 3600)
        kw = 1000 * 9.81 * q * head / A["pump_eff"] / 1000
        if v100 < 10_000:     # nothing much to drain short of the 1-in-500: no station
            continue
        pid = f"pump-{len(pump_sites) + 1:02d}"
        pump_sites.append(point(pid, lo, la, {"kind": "pumping station", "h3": c, "q_m3s": round(q, 2), "kw": round(kw),
                                              "catchment": catch, "people_500m": round(people), "substations_500m": nsub}))
        pump_rows.append((pid, v100, q, head, kw))
    pr = read(pump_sites, ["flood_river", "flood_river_rp100", "flood_river_rp10", "elevation", "slope", "wildfire",
                           "distance_to:waterways", "distance_to:substations", "distance_to:power_lines", "population"],
              "drainage pumping stations at the flood's edge")
    pi = site_index(pr)
    tot_q, tot_kw = sum(r[2] for r in pump_rows), sum(r[4] for r in pump_rows)
    project("resilience-pumps", "resilience", f"{len(pump_sites)} drainage pumping stations at the flood's edge",
            "Where the 1-in-500 flood borders what stays in 2031 (homes, the new quarters, substations), each station "
            "stands on dry ground next to it and lifts the water the flood leaves behind, in hollows and behind the "
            "canals' flood gates, back into the river: its catchment's share of the 1-in-100 flood in 48 hours. Pumps "
            "cannot hold a river back at its peak, so they do not change who is in the zone; they shorten how long "
            "streets, cellars and substations stand in water.",
            [x for s in pump_sites for x in (
                ev(f"river flood depth at {s['id']} (the station stays dry)", pi, s["id"], "values.flood_river.value", "m"),
                ev(f"distance from {s['id']} to a waterway (its outfall)", pi, s["id"], "values.distance_to:waterways.km", "km"),
                ev(f"distance from {s['id']} to a substation (its power)", pi, s["id"], "values.distance_to:substations.km", "km"))] +
            [own(f"water to clear in {pid}'s catchment, 1-in-100 flood", v, "m³", [GRIDS["hazards"]],
                 "Σ flood_river_rp100 depth × cell area over the catchment's flood cells") for pid, v, *_ in pump_rows] +
            [own("pumping capacity", tot_q, "m³/s", [GRIDS["hazards"], "data/projects/assumptions.json"], "Σ catchment volume / (pump_drain_h × 3600)"),
             own("pump power", tot_kw / 1000, "MW", [GRIDS["hazards"], "data/projects/assumptions.json"],
                 "Σ ρ g Q (worst depth + 1 m) / pump_eff"),
             own("pump power against the city's solar capacity", tot_kw / 1000 / pv_mw, "", [GRIDS["hazards"], GRIDS["energy"]],
                 "pump MW / solar MWp (power-balance)")],
            sites=pump_sites, also=["power", "shelters"])
    geo["pumps"] = geo.pop("resilience", [])     # its own file: resilience.geojson is scripts/25_resilience.py's

    # ------------------------------------------------------------------ write
    out = ROOT / "data/projects"
    (out / "data_notes.json").write_text(json.dumps(NOTES, indent=1))
    (out / "projects.json").write_text(json.dumps(projects, indent=1, default=float))
    for system, fs in geo.items():
        (out / f"{system}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": fs}))
    (out / "assumptions.json").write_text(json.dumps({k: {"value": v, "why": w} for k, (v, w) in ASSUME.items()}, indent=1))
    print(f"demand {demand_gwh:.0f} GWh, supply {supply:.0f} GWh, peak cooling {peak_cool_mw:.0f} MW, solar {pv_mw:.0f} MWp")
    print(f"shelters {len(shelters)}, routes {len(routes)}, people at risk {need:,.0f}; trees {plant:,.0f}; green {after - cc['green_ha']:+.0f} ha")


if __name__ == "__main__":
    main()
