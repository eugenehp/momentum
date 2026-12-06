"""Redesign v2, on PangeAI's H3 hexes: everyone in a hex the worst-case river flood touches moves,
then homes in the wildfire zone, most exposed first (among forest, among grassland, next to forest,
next to grassland), as far as there is room; they move into new quarters made of whole hexes of
open farmland that no hazard reaches, near rail.

Pass 2 (the wildfire pass): 350 people/ha instead of 250 (perimeter blocks of about Barcelona's
Eixample), quarters allowed a little nearer tree cover (never in or touching either zone), and every
wildfire-zone hex a candidate to move, not only the forest intermix.

Same rules as v1 (scripts/20_design.py), decided per H3 hex instead of per 50 m cell. Reads only
PangeAI exports (data/raw, receipts in log/calls.jsonl). Writes:
  data/projects/design_v2.geojson        every housing shape with `residents` and `built_m2`, for
                                         save_shapes + read_sites (the judges' check)
  data/projects/design_v2_hexes.geojson  each quarter hex, with its residents (the twin's hex blocks)
  data/projects/design_v2_green.geojson  the vacated hexes given back (wetland, forest)
  data/projects/design_v2.json           the plan's numbers
  data/derived/design_v2_cells.bin       what happens to each 50 m cell (the twin's design step)

    /tmp/simcity-venv/bin/python -I scripts/21_design_hex.py      (needs numpy, shapely, h3)
"""
import json
from math import fsum   # exactly rounded: sums over sets of hexes come out the same whatever their order
import sys
from collections import defaultdict
from pathlib import Path

import h3
import numpy as np
import shapely
from shapely.geometry import Polygon, box, mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from grid import Grid  # noqa: E402

RES = 10               # H3 resolution: the twin's hexes (twin/crates/pipeline/src/hazards.rs HEX_RES)
DENSITY = 350          # people per hectare of open land built on: dense perimeter blocks (Eixample is ~350)
FOOTPRINT_M2 = 8.0     # building footprint per resident: ~40 m² of floor, 5 storeys
FLOORS = 5             # storeys of the new quarters (FOOTPRINT_M2 x FLOORS = 40 m² of floor a resident)
MIN_QUARTER_HA = 5     # smaller clusters are dropped (a quarter, not scattered plots)
RING_WILD, RING_TREES = 0.3, 0.25   # most wildland / tree cover allowed in the ring of hexes round a quarter hex
# wildfire movers go most exposed first: weight of each WUI class's share of a hex
EXPOSURE = {"wildfire:WUI intermix, forest/shrubland/wetland": 3.0, "wildfire:WUI intermix, grassland": 2.0,
            "wildfire:WUI interface, forest/shrubland/wetland": 1.5, "wildfire:WUI interface, grassland": 1.0}
TILE_DEG = (0.0147, 0.0090)   # ~1 km tiles for the staying city's shapes
HA_DEG2 = 10_000 / (111_320 * np.cos(np.radians(52.4)) * 111_320)

n = np.nan_to_num
hz = Grid(ROOT / "data/raw/grids/hazards_50m.tif")
lc = Grid(ROOT / "data/raw/grids/landcover_50m.tif")
cx = Grid(ROOT / "data/raw/grids/context_50m.tif")
H, W = hz.h, hz.w
ha = hz.cell_ha()[:, None] * np.ones((1, W))
inside = np.isfinite(cx["population"])
pop = n(cx["population"])
fz, wz = n(hz["flood_river:in_zone"]), n(hz["wildfire:in_zone"])
mixf = n(hz["wildfire:WUI intermix, forest/shrubland/wetland"])
exposure = sum(w * n(hz[b]) for b, w in EXPOSURE.items())
water = n(lc["land_cover:water"])
open_ = n(lc["land_cover:cropland"]) + n(lc["land_cover:grassland"])
trees = n(lc["land_cover:tree cover"])
farmland = n(hz["wildfire:non-WUI other land cover"])
wildland = n(hz["wildfire:non-WUI wildland, forest/shrubland/wetland"]) + n(hz["wildfire:non-WUI wildland, grassland"])
lon = hz.tie[0] + (np.arange(W) + 0.5) * hz.scale[0]
lat = hz.tie[1] - (np.arange(H) + 0.5) * hz.scale[1]
LON, LAT = np.meshgrid(lon, lat)

# ---- 1. every 50 m cell to its hex, and each hex's sums
cell_hex = np.empty((H, W), dtype=object)
for j in range(H):
    for i in range(W):
        cell_hex[j, i] = h3.latlng_to_cell(LAT[j, i], LON[j, i], RES)
hexes = defaultdict(list)                        # hex -> flat cell indices
for k, c in enumerate(cell_hex.ravel()):
    hexes[c].append(k)
def agg(a, how="mean"):
    a = a.ravel()
    return {c: (a[ks].mean() if how == "mean" else a[ks].sum() if how == "sum" else a[ks].max()) for c, ks in hexes.items()}
h_pop, h_ha = agg(pop, "sum"), agg(ha, "sum")
h_fz, h_wz = agg((fz > 0).astype(float), "max"), agg((wz > 0).astype(float), "max")
h_mixf, h_open, h_farm, h_exp = agg(mixf), agg(open_), agg(farmland), agg(exposure)
h_wild, h_trees, h_water = agg(wildland), agg(trees), agg(water)
h_inside = agg((~inside).astype(float), "max")      # 1 if any cell is outside the export
boundary = shape(json.load(open(ROOT / "data/boundary/city.geojson"))["features"][0]["geometry"])
protected = unary_union([shape(f["geometry"]) for f in json.load(open(ROOT / "data/raw/features/protected_areas.geojson"))["features"]])
def hex_poly(c):
    return Polygon([(lng, la) for la, lng in h3.cell_to_boundary(c)])
def disk_mean(d, c, k):
    v = [d[x] for x in h3.grid_disk(c, k) if x in d]
    return sum(v) / len(v) if v else 0.0
def disk_max(d, c, k):
    return max((d[x] for x in h3.grid_disk(c, k) if x in d), default=0.0)

# ---- 2. who moves: every hex the flood touches; then homes among forest, as far as there is room
flood_hex = {c for c in hexes if h_fz[c] > 0}
forest_all = sorted((c for c in hexes if h_wz[c] > 0 and c not in flood_hex and h_pop[c] > 0), key=lambda c: (-h_exp[c], c))

# ---- 3. where they go: whole hexes of open farmland with no hazard anywhere in them, little
# wildland or tree cover in the ring round them, wholly inside the export and the boundary, not protected
cand = []
for c in hexes:
    if h_inside[c] or h_fz[c] or h_wz[c]:
        continue
    if h_open[c] < 0.6 or h_farm[c] < 0.6 or h_water[c] >= 0.1:
        continue
    if disk_mean(h_wild, c, 1) > RING_WILD or disk_mean(h_trees, c, 1) > RING_TREES:
        continue
    p = hex_poly(c)
    if not boundary.contains(p) or (not protected.is_empty and protected.intersects(p)):
        continue
    cand.append(c)
rails = [shape(f["geometry"]) for f in json.load(open(ROOT / "data/raw/features/railways.geojson"))["features"]]
tree = shapely.STRtree(rails)
m_per_deg = 111_320 * np.cos(np.radians(52.4))
centres = {c: h3.cell_to_latlng(c) for c in cand}
_, dist = tree.query_nearest(shapely.points([centres[c][1] for c in cand], [centres[c][0] for c in cand]), return_distance=True, all_matches=False)
rail_m = dict(zip(cand, dist * m_per_deg))
cap = {c: h_open[c] * h_ha[c] * DENSITY for c in cand}
order = sorted(cand, key=lambda c: rail_m[c])

target = fsum(h_pop[c] for c in flood_hex) + fsum(h_pop[c] for c in forest_all)
excluded = set()
for _ in range(10):
    chosen, placed = [], 0.0
    for c in order:
        if c in excluded:
            continue
        if placed >= target:
            break
        chosen.append(c)
        placed += cap[c]
    chosen_set = set(chosen)
    clusters, seen = [], set()
    for c in chosen:                              # connected clusters of hexes
        if c in seen:
            continue
        stack, cl = [c], []
        seen.add(c)
        while stack:
            q = stack.pop()
            cl.append(q)
            for nb in h3.grid_disk(q, 1):
                if nb in chosen_set and nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        clusters.append(cl)
    small = [cl for cl in clusters if fsum(h_ha[c] for c in cl) < MIN_QUARTER_HA]
    if not small:
        break
    for cl in small:
        excluded.update(cl)
room = sum(cap[c] for c in chosen)
flood_people = fsum(h_pop[c] for c in flood_hex)
if room < flood_people:
    sys.exit(f"not enough safe land even for the flood zone: {room:,.0f} places for {flood_people:,.0f}")
forest_hex, left = set(), room - flood_people
for c in forest_all:
    if h_pop[c] <= left:
        forest_hex.add(c)
        left -= h_pop[c]
vacated = flood_hex | forest_hex
moved = fsum(h_pop[c] for c in vacated)
scale = moved / room                               # never denser than DENSITY

# ---- 4. shapes
feats, hex_feats = [], []
for q, cl in enumerate(sorted(clusters, key=lambda cl: -len(cl)), start=1):
    qid = f"quarter-{q:02d}"
    res = {c: cap[c] * scale + h_pop[c] for c in cl}   # newcomers, plus the few who live there today
    g = unary_union([hex_poly(c) for c in cl])
    r = sum(res.values())
    feats.append({"id": qid, "kind": "new quarter", "geometry": g, "residents": r, "built_m2": r * FOOTPRINT_M2, "floors": FLOORS,
                  "area_ha": fsum(h_ha[c] for c in cl), "hexes": len(cl), "rail_m": min(rail_m[c] for c in cl)})
    for c in cl:
        hex_feats.append({"type": "Feature", "id": c, "properties": {"quarter": qid, "h3": c, "residents": round(res[c], 1)},
                          "geometry": mapping(hex_poly(c))})
vacated_shape = unary_union([hex_poly(c) for c in vacated]).buffer(0.00002)
# The flood zone's own 50 m cells, a quarter cell wider: read_sites counts a shape's residents in the
# zone by today's people on its grid, so a hex-edged shape that still overlaps a flood cell's edge keeps
# a few people "in" the flood. Cutting the cells themselves out of every shape takes that to none.
fj, fi = np.nonzero(fz > 0)
dx, dy = hz.scale
flood_cells = unary_union([box(hz.tie[0] + i * dx, hz.tie[1] - (j + 1) * dy, hz.tie[0] + (i + 1) * dx, hz.tie[1] - j * dy)
                           for j, i in zip(fj, fi)]).buffer(dx / 4, join_style="mitre")
def dry(g):
    """g without the flood's cells, its slivers dropped (the largest part always stays)."""
    d = g.difference(flood_cells)
    parts = [p for p in getattr(d, "geoms", [d]) if p.geom_type == "Polygon" and not p.is_empty]
    if not parts:
        return g
    return unary_union([p for p in parts if p.area >= 0.5 * HA_DEG2] or [max(parts, key=lambda p: p.area)]).simplify(0.00002)
for f in feats:
    f["geometry"] = dry(f["geometry"])
quarters_shape = unary_union([f["geometry"] for f in feats])
gone_or_new = vacated | {c for cl in clusters for c in cl}
stay_pop = np.array([0.0 if c in gone_or_new else p for c, p in zip(cell_hex.ravel(), pop.ravel())]).reshape(H, W)
x0, y0 = hz.tie[0], hz.tie[1] - H * hz.scale[1]
nx, ny = int(np.ceil(W * hz.scale[0] / TILE_DEG[0])), int(np.ceil(H * hz.scale[1] / TILE_DEG[1]))
orphans = []
for ty in range(ny):
    for tx in range(nx):
        t = box(x0 + tx * TILE_DEG[0], y0 + ty * TILE_DEG[1], x0 + (tx + 1) * TILE_DEG[0], y0 + (ty + 1) * TILE_DEG[1])
        mask = (LON >= t.bounds[0]) & (LON < t.bounds[2]) & (LAT >= t.bounds[1]) & (LAT < t.bounds[3])
        r = float(stay_pop[mask].sum())
        if r <= 0:
            continue
        g = t.intersection(boundary).difference(vacated_shape).difference(quarters_shape).simplify(0.00005)
        polys = [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and not p.is_empty]
        if not polys:
            orphans.append((t.centroid, r))
            continue
        g = unary_union([p for p in polys if p.area >= 2 * HA_DEG2] or [max(polys, key=lambda p: p.area)])
        g = dry(g)
        built = float(n(cx["built_surface"])[mask].ravel()[[c not in gone_or_new for c in cell_hex[mask].ravel()]].sum())
        feats.append({"id": f"stay-{tx:02d}-{ty:02d}", "kind": "staying city", "geometry": g, "residents": r, "built_m2": built})
staying = [f for f in feats if f["kind"] == "staying city"]
for c, r in orphans:
    min(staying, key=lambda f: f["geometry"].distance(c))["residents"] += r
assert abs(sum(f["residents"] for f in feats) - pop.sum()) < 1, "everyone stays"

# ---- 5. what read_sites should find (residents spread by today's people, as probe aede0cf708aea62c showed)
pts = shapely.points(LON.ravel(), LAT.ravel())
def zone_estimate(f):
    m = shapely.contains(f["geometry"], pts).reshape(H, W)
    w = pop * m
    base = w if w.sum() > 0 else ha * m
    if base.sum() == 0:      # a sliver with no cell centre in it
        return 0.0, 0.0
    return float(f["residents"] * (base * (fz > 0)).sum() / base.sum()), float(f["residents"] * (base * wz).sum() / base.sum())
est = np.array([zone_estimate(f) for f in feats])

# ---- 6. outputs
cells = np.zeros((H, W), np.uint8)
status = {**{c: 1 for c in flood_hex}, **{c: 2 for c in forest_hex}, **{c: 3 for cl in clusters for c in cl}}
for j in range(H):
    for i in range(W):
        cells[j, i] = status.get(cell_hex[j, i], 0)
(ROOT / "data/derived").mkdir(exist_ok=True)
with open(ROOT / "data/derived/design_v2_cells.bin", "wb") as fh:
    fh.write(b"DSG1" + np.array([W, H], "<u4").tobytes() + np.array([hz.tie[0], hz.tie[1], hz.scale[0], hz.scale[1]], "<f8").tobytes() + cells.tobytes())
lived = {c for c in vacated if h_pop[c] > 0}
green = [{"type": "Feature", "id": f"green-{kind}", "properties": {"kind": kind, "area_ha": round(fsum(h_ha[c] for c in hs), 1), "hexes": len(hs)},
          "geometry": mapping(unary_union([hex_poly(c) for c in hs]))}
         for kind, hs in (("wetland", flood_hex & lived), ("forest", forest_hex & lived))]
summary = {
    "design": "v2 on H3 hexes (resolution %d), wildfire pass: flood-touched hexes, then wildfire-zone homes most exposed first, move to new quarters of whole farmland hexes near rail" % RES,
    "h3_resolution": RES,
    "residents_total": round(sum(f["residents"] for f in feats)),
    "moved": round(moved),
    "moved_from_flood": round(flood_people),
    "moved_from_forest": round(fsum(h_pop[c] for c in forest_hex)),
    "moved_from_wildfire": round(fsum(h_pop[c] for c in forest_hex)),
    "staying_in_wildfire_hexes": round(fsum(h_pop[c] for c in forest_all if c not in forest_hex)),
    "staying_among_forest": round(fsum(h_pop[c] for c in forest_all if c not in forest_hex and h_mixf[c] >= 0.5)),
    "quarters": len(clusters),
    "quarter_hexes": sum(len(cl) for cl in clusters),
    "quarters_ha": round(fsum(h_ha[c] for cl in clusters for c in cl), 1),
    "density_per_ha": DENSITY,
    "density_actual_per_ha": round(moved / fsum(h_open[c] * h_ha[c] for cl in clusters for c in cl), 1),
    "vacated_hexes": {"flood": len(flood_hex), "forest": len(forest_hex)},
    "vacated_ha": {"flood_plain_to_wetland": green[0]["properties"]["area_ha"], "forest_plots_to_forest": green[1]["properties"]["area_ha"]},
    "features": len(feats),
    "vertices": int(sum(len(shapely.get_coordinates(f["geometry"])) for f in feats)),
    "estimated_in_zone": {"flood_river": round(float(est[:, 0].sum())), "wildfire": round(float(est[:, 1].sum()))},
    "today_in_zone": {"flood_river": 32484, "wildfire": 201632, "call": "a1064478d4cc99c9"},
    "sources": {"grids": ["3006536abf963ada", "38180474ecad2fd5", "7c8cc0f11d6ada25"], "features": ["885546ad4f9a7c0a", "2328ac5484a4d0f5"], "rule": "aede0cf708aea62c"},
}
(ROOT / "data/projects").mkdir(exist_ok=True)
def fc(fs):
    return {"type": "FeatureCollection", "features": fs}
json.dump(fc([{"type": "Feature", "id": f["id"], "properties": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in f.items() if k != "geometry"},
               "geometry": mapping(shapely.set_precision(f["geometry"], 1e-6))} for f in feats]), open(ROOT / "data/projects/design_v2.geojson", "w"))
json.dump(fc(hex_feats), open(ROOT / "data/projects/design_v2_hexes.geojson", "w"))
json.dump(fc(green), open(ROOT / "data/projects/design_v2_green.geojson", "w"))
json.dump(summary, open(ROOT / "data/projects/design_v2.json", "w"), indent=2)
print(json.dumps(summary, indent=2))
