"""Redesign v1: move everyone out of the worst-case river flood zone and out of homes among
forest (wildfire intermix), into new quarters on open farmland that no hazard reaches, near rail.

Reads only PangeAI exports (data/raw, receipts in log/calls.jsonl). Writes:
  data/projects/design_v1.geojson   every housing shape with `residents` and `built_m2`, ready for
                                    save_shapes + read_sites (the judges' check)
  data/projects/design_v1.json      the plan's numbers, each with its source and step
  data/derived/design_v1_pop.npy    design population per 50 m cell (for the twin)

    /tmp/simcity-venv/bin/python -I scripts/20_design.py      (needs numpy + shapely)

How read_sites counts (probe aede0cf708aea62c): a polygon's residents are spread by today's
population inside it, at GHSL's 100 m. So the staying city's shapes cut the vacated areas out,
with a margin of 2 cells (100 m) round the flood zone; the quarters sit on land where no hazard
reaches within 100 m.
"""
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import box, mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from grid import Grid  # noqa: E402

DENSITY = 250          # people per hectare of open land built on: dense city blocks, like Berlin's Gruenderzeit districts
FOOTPRINT_M2 = 8.0     # building footprint per resident: ~40 m² of floor, 5 storeys
MIN_QUARTER_HA = 5     # smaller clusters are dropped (a quarter, not scattered plots)
TILE_DEG = (0.0147, 0.0090)   # ~1 km tiles for the staying city's shapes
FLOOD_MARGIN = 0       # cells round the flood zone that move too (read_sites decides if more are needed)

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
water = n(lc["land_cover:water"])
open_ = n(lc["land_cover:cropland"]) + n(lc["land_cover:grassland"])
trees = n(lc["land_cover:tree cover"])


def dilate(m, r):
    p = np.pad(m, r)
    out = np.zeros_like(m)
    for dj in range(-r, r + 1):
        for di in range(-r, r + 1):
            out |= p[r + dj : r + dj + H, r + di : r + di + W]
    return out


def mean_around(a, r):
    p = np.pad(a, r)
    return sum(p[r + dj : r + dj + H, r + di : r + di + W] for dj in range(-r, r + 1) for di in range(-r, r + 1)) / (2 * r + 1) ** 2


def cell_box(i, j):
    w, n_ = hz.tie[0] + i * hz.scale[0], hz.tie[1] - j * hz.scale[1]
    return box(w, n_ - hz.scale[1], w + hz.scale[0], n_)


def cells_union(mask):
    """Union of a mask's cells, merged row run by row run first (fast)."""
    parts = []
    for j in range(H):
        row = mask[j]
        i = 0
        while i < W:
            if row[i]:
                k = i
                while k < W and row[k]:
                    k += 1
                w, n_ = hz.tie[0] + i * hz.scale[0], hz.tie[1] - j * hz.scale[1]
                parts.append(box(w, n_ - hz.scale[1], hz.tie[0] + k * hz.scale[0], n_))
                i = k
            else:
                i += 1
    return unary_union(parts)


# ---- 1. who moves: everyone in the flood zone; then homes among forest, most surrounded first,
# as far as the safe land below has room (decided after the quarters are found)
flood_out = dilate(fz > 0, FLOOD_MARGIN) & inside
forest_all = (mixf >= 0.5) & ~flood_out & inside
moved = pop[flood_out | forest_all].sum()   # the target; trimmed to the room there is

# ---- 2. where they go: open land, no hazard within 100 m, almost no trees within 150 m, not protected
protected = unary_union([shape(f["geometry"]) for f in json.load(open(ROOT / "data/raw/features/protected_areas.geojson"))["features"]])
boundary = shape(json.load(open(ROOT / "data/boundary/city.geojson"))["features"][0]["geometry"])
lon = hz.tie[0] + (np.arange(W) + 0.5) * hz.scale[0]
lat = hz.tie[1] - (np.arange(H) + 0.5) * hz.scale[1]
LON, LAT = np.meshgrid(lon, lat)
pts = shapely.points(LON.ravel(), LAT.ravel())
in_protected = shapely.contains(protected, pts).reshape(H, W) if not protected.is_empty else np.zeros((H, W), bool)
in_boundary = shapely.contains(boundary, pts).reshape(H, W)
hazard_near = dilate((fz > 0) | (wz > 0), 2)
# inside the judged boundary: export_grid leaves cells outside the area empty, so stay 2 cells clear of them
interior = ~dilate(~inside, 2)
# farmland by the WUI map too (its own classes): building next to wildland would make new interface
wildland = n(hz["wildfire:non-WUI wildland, forest/shrubland/wetland"]) + n(hz["wildfire:non-WUI wildland, grassland"])
farmland = n(hz["wildfire:non-WUI other land cover"])
cand = (in_boundary & interior & ~hazard_near & (open_ >= 0.6) & (mean_around(trees, 3) <= 0.10) & ~in_protected & (water < 0.1)
        & (farmland >= 0.6) & (mean_around(wildland, 2) <= 0.2))
cap = np.where(cand, open_ * ha * DENSITY, 0.0)

# near rail first (transit where people will live): distance from each candidate to the nearest track
rails = [shape(f["geometry"]) for f in json.load(open(ROOT / "data/raw/features/railways.geojson"))["features"]]
tree = shapely.STRtree(rails)
ci = np.flatnonzero(cand.ravel())
_, dist_deg = tree.query_nearest(pts[ci], return_distance=True, all_matches=False)
m_per_deg = 111_320 * np.cos(np.radians(52.4))       # metres per degree of longitude here (conservative)
dist_m = np.full(H * W, np.inf)
dist_m[ci] = dist_deg * m_per_deg

# fill nearest-to-rail first, then keep only clusters of a quarter's size, and refill until all are housed
chosen = np.zeros((H, W), bool)
order = ci[np.argsort(dist_m[ci])]
excluded = np.zeros(H * W, bool)
for _ in range(10):
    chosen[:] = False
    placed = 0.0
    for k in order:
        if excluded[k]:
            continue
        if placed >= moved:
            break
        chosen.flat[k] = True
        placed += cap.flat[k]
    # connected components (4-neighbour) of the chosen cells
    lab = np.zeros((H, W), int)
    nlab = 0
    for k in np.flatnonzero(chosen.ravel()):
        if lab.flat[k]:
            continue
        nlab += 1
        stack = [k]
        lab.flat[k] = nlab
        while stack:
            q = stack.pop()
            j, i = divmod(q, W)
            for jj, ii in ((j - 1, i), (j + 1, i), (j, i - 1), (j, i + 1)):
                if 0 <= jj < H and 0 <= ii < W and chosen[jj, ii] and not lab[jj, ii]:
                    lab[jj, ii] = nlab
                    stack.append(jj * W + ii)
    small = [c for c in range(1, nlab + 1) if ha[lab == c].sum() < MIN_QUARTER_HA]
    if not small:
        break
    for c in small:
        excluded[np.flatnonzero((lab == c).ravel())] = True

# never denser than DENSITY: the quarters only scale down, so the total is exact
add = np.where(chosen, cap, 0.0)
room = add.sum()
if room < pop[flood_out].sum():
    sys.exit(f"not enough safe land even for the flood zone: {room:,.0f} places; lower MIN_QUARTER_HA or raise DENSITY")
# forest homes by how surrounded they are, until the room runs out (whole cells only)
forest_out = np.zeros_like(forest_all)
left = room - pop[flood_out].sum()
for k in np.flatnonzero(forest_all.ravel())[np.argsort(-mixf[forest_all])]:
    if pop.flat[k] > left:
        continue
    forest_out.flat[k] = True
    left -= pop.flat[k]
vacate = flood_out | forest_out
moved = pop[vacate].sum()
newpop = np.where(vacate, 0.0, pop)
add *= moved / room
newpop += add
assert abs(newpop.sum() - pop.sum()) < 1, (newpop.sum(), pop.sum())

# ---- 3. shapes for save_shapes / read_sites
feats = []
for c in range(1, lab.max() + 1):
    m = lab == c
    if not m.any():
        continue
    g = cells_union(m).simplify(0.00003)
    r = float(newpop[m].sum())   # newcomers and the few who live there today
    feats.append({"id": f"quarter-{c:02d}", "kind": "new quarter", "geometry": g, "residents": r,
                  "built_m2": r * FOOTPRINT_M2, "area_ha": float(ha[m].sum()),
                  "rail_m": float(dist_m.reshape(H, W)[m].min())})
# cut out of the staying city: every flood cell (residents spread back there would count in the zone),
# and forest patches of 3 ha or more (smaller ones are wildfire zone like the city round them)
HA_DEG2 = 10_000 / (111_320 * np.cos(np.radians(52.4)) * 111_320)
forest_big = [g for g in getattr(cells_union(forest_out), "geoms", [cells_union(forest_out)]) if g.area >= 3 * HA_DEG2]
vacated_shape = unary_union([cells_union(flood_out), *forest_big]).buffer(0.00005).simplify(0.00015)
quarters_shape = unary_union([f["geometry"] for f in feats])
stay = newpop * ~chosen
x0, y0 = hz.tie[0], hz.tie[1] - H * hz.scale[1]
nx = int(np.ceil(W * hz.scale[0] / TILE_DEG[0]))
ny = int(np.ceil(H * hz.scale[1] / TILE_DEG[1]))
orphans = []   # tiles with residents but no shape left: their people join the nearest staying shape
for ty in range(ny):
    for tx in range(nx):
        t = box(x0 + tx * TILE_DEG[0], y0 + ty * TILE_DEG[1], x0 + (tx + 1) * TILE_DEG[0], y0 + (ty + 1) * TILE_DEG[1])
        mask = (LON >= t.bounds[0]) & (LON < t.bounds[2]) & (LAT >= t.bounds[1]) & (LAT < t.bounds[3])
        r = float(stay[mask].sum())
        if r <= 0:
            continue
        g = t.intersection(boundary).difference(vacated_shape).difference(quarters_shape).simplify(0.0001)
        polys = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and not q.is_empty]
        if not polys:
            orphans.append((t.centroid, r))
            continue
        # slivers under 2 ha left between cut-outs hold few people: read_sites spreads the tile's
        # residents over the parts that stay, by today's people in them (the largest part always stays)
        g = unary_union([q for q in polys if q.area >= 2 * HA_DEG2] or [max(polys, key=lambda q: q.area)])
        built = float(n(cx["built_surface"])[mask & ~vacate].sum())
        feats.append({"id": f"stay-{tx:02d}-{ty:02d}", "kind": "staying city", "geometry": g, "residents": r, "built_m2": built})
staying = [f for f in feats if f["kind"] == "staying city"]
for c, r in orphans:
    min(staying, key=lambda f: f["geometry"].distance(c))["residents"] += r
assert abs(sum(f["residents"] for f in feats) - pop.sum()) < 1, "everyone stays"

# ---- 4. what read_sites should find, on its own measure (today's people spread residents)
def zone_estimate(f):
    g = f["geometry"]
    m = shapely.contains(g, pts).reshape(H, W)
    w = pop * m
    if w.sum() > 0:  # spread like read_sites: by today's people
        return float(f["residents"] * (w * (fz > 0)).sum() / w.sum()), float(f["residents"] * (w * wz).sum() / w.sum())
    a = ha * m       # no one there today: by area
    return float(f["residents"] * (a * fz).sum() / a.sum()), float(f["residents"] * (a * wz).sum() / a.sum())

est = np.array([zone_estimate(f) for f in feats])
verts = sum(len(shapely.get_coordinates(f["geometry"])) for f in feats)
summary = {
    "design": "v1: flood zone + homes among forest move to new quarters on safe farmland near rail",
    "residents_total": round(sum(f["residents"] for f in feats)),
    "moved": round(float(moved)),
    "moved_from_flood": round(float(pop[flood_out].sum())),
    "moved_from_forest": round(float(pop[forest_out].sum())),
    "staying_among_forest": round(float(pop[forest_all & ~forest_out].sum())),
    "quarters": sum(f["kind"] == "new quarter" for f in feats),
    "quarters_ha": round(sum(f.get("area_ha", 0) for f in feats), 1),
    "farmland_built_ha": round(float((open_ * ha)[chosen].sum()), 1),
    "density_per_ha": DENSITY,
    "density_actual_per_ha": round(float(moved / (open_ * ha)[chosen].sum()), 1),
    "features": len(feats),
    "vertices": int(verts),
    "estimated_in_zone": {"flood_river": round(float(est[:, 0].sum())), "wildfire": round(float(est[:, 1].sum()))},
    "today_in_zone": {"flood_river": 32484, "wildfire": 201632, "call": "a1064478d4cc99c9"},
    "sources": {"grids": ["3006536abf963ada", "38180474ecad2fd5", "7c8cc0f11d6ada25"], "features": ["885546ad4f9a7c0a", "2328ac5484a4d0f5"],
                "rule": "aede0cf708aea62c"},
}
(ROOT / "data/projects").mkdir(exist_ok=True)
(ROOT / "data/derived").mkdir(exist_ok=True)
np.save(ROOT / "data/derived/design_v1_pop.npy", newpop.astype(np.float32))
json.dump({"type": "FeatureCollection", "features": [
    {"type": "Feature", "id": f["id"], "properties": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in f.items() if k != "geometry"},
     "geometry": mapping(shapely.set_precision(f["geometry"], 1e-6))} for f in feats]},
    open(ROOT / "data/projects/design_v1.geojson", "w"))
# for the twin (twin/crates/pipeline/src/design.rs): what happens to each 50 m cell, on the hazard grid
#   "DSG1", u32 w, u32 h, f64 west, north (outer corner of cell 0, 0), f64 cell width, height (degrees),
#   then u8[w*h], row 0 north: 0 stays, 1 vacated (flood), 2 vacated (forest), 3 new quarter
cells = np.zeros((H, W), np.uint8)
cells[flood_out] = 1
cells[forest_out] = 2
cells[chosen] = 3
with open(ROOT / "data/derived/design_v1_cells.bin", "wb") as fh:
    fh.write(b"DSG1" + np.array([W, H], "<u4").tobytes() + np.array([hz.tie[0], hz.tie[1], hz.scale[0], hz.scale[1]], "<f8").tobytes() + cells.tobytes())
# the vacated land, given back: flood plain to wetland and meadow, forest plots back to forest
# (only cells that had homes: the rest of the zone is lake, field or forest already)
lived = (pop > 0) | (n(cx["built_surface"]) > 0)
green = [{"type": "Feature", "id": f"green-{kind}", "properties": {"kind": kind, "area_ha": round(float(ha[m].sum()), 1)},
          "geometry": mapping(shapely.set_precision(cells_union(m).simplify(0.0001), 1e-6))}
         for kind, m in (("wetland", flood_out & lived), ("forest", forest_out & lived))]
json.dump({"type": "FeatureCollection", "features": green}, open(ROOT / "data/projects/design_v1_green.geojson", "w"))
summary["vacated_ha"] = {"flood_plain_to_wetland": green[0]["properties"]["area_ha"], "forest_plots_to_forest": green[1]["properties"]["area_ha"]}
json.dump(summary, open(ROOT / "data/projects/design_v1.json", "w"), indent=2)
print(json.dumps(summary, indent=2))
