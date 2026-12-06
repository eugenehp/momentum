#!/usr/bin/env python3
"""The bonus model's data as extra basemaps in the twin: one image per terrain tile, picked in the
twin's Map / Satellite / Hybrid switch.

    /tmp/simcity-venv/bin/python -I model/twin_layers.py      (needs numpy, rasterio, pillow)

Writes twin/web/data/potsdam/model/layers.json and model/<set>/<level>/t_<i>_<j>.jpg, cut to the
terrain tiles exactly as the pipeline's aerial imagery is (twin/crates/pipeline/src/basemap.rs):
pixel row 0 is a tile's northern edge, column 0 its western edge. The city frame is linear in
lon/lat (geom.rs Proj), so each tile is a lon/lat rectangle.

Sets, each with its receipts:
  s2_<year>  every Sentinel-2 scene in model/scenes.json (pulled with ./cli.sh sentinel): s2_2025, the
             model's input (find_scenes 6c597a14529ecf56), and s2_2021 (b0e5af4ee0ff9711), for building sites
  landcover  ESA WorldCover 2021 at 10 m, the class with the largest share (12 export_grid boxes)
  finds      the 2025 scene greyed, the river-flood and wildfire zones (export_grid 3006536abf963ada)
             tinted, and the model's finds (model/finds.geojson) on top
  ...        every other PangeAI grid in data/raw/grids (DATA below), in the twin's "More layers" list
Outside the city boundary (find_place 39e8dfc8fa4b7d2c) everything is dimmed.
"""
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.features import rasterize
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model"))
import sentinel  # noqa: E402
import twin_finds  # noqa: E402
WEB = ROOT / "twin/web/data/potsdam"
OUT = WEB / "model"
LEVELS = [("lo", 256, 80), ("hi", 512, 84)]  # longest tile side in pixels, JPEG quality
DIM = 0.45                                   # brightness outside the boundary
GAIN, GAMMA = 1.7, 0.85                      # Sentinel-2 display stretch

SCENES = json.loads((ROOT / "model/scenes.json").read_text())   # key -> find_scenes call_id (model/sentinel.py)
MODEL_SCENE = "s2_2025"                                         # the one the model reads
HAZARDS_CALL = "3006536abf963ada"
BOUNDARY_CALL = "39e8dfc8fa4b7d2c"

# ESA WorldCover's own colours, in the band order of the land_cover export
LANDCOVER = [
    ("tree cover", "#006400"), ("shrubland", "#ffbb22"), ("grassland", "#ffff4c"), ("cropland", "#f096ff"),
    ("built-up", "#fa0000"), ("bare", "#b4b4b4"), ("snow and ice", "#f0f0f0"), ("water", "#0064c8"),
    ("wetland", "#0096a0"), ("mangroves", "#00cf75"), ("moss and lichen", "#fae6a0"),
]
FLOOD_TINT, FIRE_TINT = (40, 120, 255), (255, 120, 20)
# each class of find in its colour: the same as the twin's finds layer (web/model-finds.js FIND_CLASSES)
FIND_COLOURS = {"building": "#e63946", "liveable": "#8338ec", "building site": "#ffbe0b", "park": "#06d6a0", "built-up": "#c2008f"}
FIND_NAMES = {"building": "buildings", "liveable": "liveable: paved, streets, yards", "building site": "building sites", "park": "parks and green", "built-up": "built-up"}

# Every other PangeAI grid in the repo, in the twin's "More layers" list, over the 2025 scene in grey.
# Sums (people, built surface, biomass) are per 50 m cell, as export_grid makes them.
# (id, group, name, file, band or class prefix, how, ramp or palette, unit, about)
# how: "ramp" colours every cell; "depth" only cells over 0; "classes" the class with the largest share.
GRIDS = {"context_50m": "7c8cc0f11d6ada25", "energy_climate_50m": "8226f15d36a4e2ca",
         "hazards_50m": HAZARDS_CALL, "buildings_50m": None}
SUSCEPT = ["#ffffcc", "#fed976", "#fd8d3c", "#e31a1c", "#800026"]
DATA = [
    ("population", "People and buildings", "Residents 2025", "context_50m", "population", "ramp", "magma", "people per 50 m cell", "GHSL 2025, 100 m."),
    ("built_surface", "People and buildings", "Built-up surface 2025", "context_50m", "built_surface", "ramp", "magma", "m² per 50 m cell", "GHSL 2025, 100 m."),
    ("building_height", "People and buildings", "Building height", "buildings_50m", "building_height_100m", "ramp", "magma", "m", "Mean building height, 100 m."),
    ("tree_height", "Land", "Tree height 2020", "context_50m", "tree_height", "ramp", "greens", "m", "Tree canopy height, 10 m."),
    ("greenness", "Land", "Greenness (NDVI) 2024", "context_50m", "greenness", "ramp", "greens", "NDVI", "250 m."),
    ("biomass", "Land", "Biomass carbon 2010", "context_50m", "biomass", "ramp", "greens", "Mg C per 50 m cell", "Above-ground living biomass carbon, 300 m."),
    ("water_occurrence", "Land", "Surface water 1984-2021", "context_50m", "water_occurrence", "ramp", "blues", "% of months with water", "30 m."),
    ("elevation", "Land", "Elevation", "context_50m", "elevation", "ramp", "spectral", "m", "30 m."),
    ("slope", "Land", "Slope", "context_50m", "slope", "ramp", "magma", "degrees", "30 m."),
    ("solar_pvout", "Energy and climate", "Solar yield", "energy_climate_50m", "solar_pvout", "ramp", "magma", "kWh per kWp per day", "1 km: the city-wide differences are small."),
    ("solar_ghi", "Energy and climate", "Sunshine (GHI)", "energy_climate_50m", "solar_ghi", "ramp", "magma", "kWh per m² per day", "250 m."),
    ("wind_speed", "Energy and climate", "Wind speed at 100 m", "energy_climate_50m", "wind_speed_100m", "ramp", "viridis", "m/s", "1 km."),
    ("wind_power", "Energy and climate", "Wind power at 100 m", "energy_climate_50m", "wind_power_100m", "ramp", "viridis", "W/m²", "1 km."),
    ("cooling_dd", "Energy and climate", "Cooling degree days 2041-2060", "energy_climate_50m", "cooling_degree_days", "ramp", "magma", "degree days a year (base 18 °C)", "High-emissions scenario, ~28 km: one value sets the city's climate."),
    ("hot_days", "Energy and climate", "Hot days 2041-2060", "energy_climate_50m", "hot_days", "ramp", "magma", "days a year above 35 °C", "High-emissions scenario, ~28 km. Under the 30-day zone rule."),
    ("flood_rp500", "Hazards", "River flood 1-in-500", "hazards_50m", "flood_river", "depth", "blues", "m deep", "JRC v2.1, 90 m: the worst case."),
    ("flood_rp100", "Hazards", "River flood 1-in-100", "hazards_50m", "flood_river_rp100", "depth", "blues", "m deep", "JRC v2.1, 90 m."),
    ("flood_rp10", "Hazards", "River flood 1-in-10", "hazards_50m", "flood_river_rp10", "depth", "blues", "m deep", "JRC v2.1, 90 m."),
    ("wildfire_wui", "Hazards", "Wildfire: wildland-urban interface", "hazards_50m", "wildfire:", "classes",
     {"WUI intermix, forest/shrubland/wetland": "#b30000", "WUI interface, forest/shrubland/wetland": "#e34a33",
      "WUI intermix, grassland": "#fc8d59", "WUI interface, grassland": "#fdbb84",
      "non-WUI wildland, forest/shrubland/wetland": "#31a354", "non-WUI wildland, grassland": "#addd8e"},
     "", "Global WUI 2020 and 2017-2024 burns, 10 m."),
    ("landslide", "Hazards", "Landslide susceptibility", "energy_climate_50m", "landslide:", "classes",
     dict(zip(["very low", "low", "moderate", "high", "very high"], SUSCEPT)), "", "1 km classes."),
    ("liquefaction", "Hazards", "Liquefaction susceptibility", "energy_climate_50m", "liquefaction:", "classes",
     dict(zip(["very low", "low", "moderate", "high", "very high"], SUSCEPT)), "", "1 km classes; how quake shaking is scored."),
]
RAMPS = {
    "magma": ["#000004", "#3b0f70", "#8c2981", "#de4968", "#fe9f6d", "#fcfdbf"],
    "viridis": ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"],
    "greens": ["#f7fcf5", "#c7e9c0", "#74c476", "#238b45", "#00441b"],
    "blues": ["#c6dbef", "#6baed6", "#2171b5", "#08519c", "#08306b"],
    "spectral": ["#2b83ba", "#abdda4", "#ffffbf", "#fdae61", "#d7191c"],
}
DATA_ALPHA = 0.85


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def calls(tool, note_has):
    """call_ids of logged calls of a tool whose note contains note_has, in log order."""
    out = []
    for line in open(ROOT / "log/calls.jsonl"):
        e = json.loads(line)
        if e["tool"] == tool and note_has in (e.get("note") or ""):
            out.append(e["call_id"])
    return out


def scene(key):
    """A pulled scene (model/sentinel.py: data/raw/scenes/), in its own CRS: (array 3xHxW, transform, crs, date)."""
    date = sentinel.save(key, SCENES[key])
    with rasterio.open(ROOT / f"data/raw/scenes/{key}_{date}.tif") as r:
        return r.read(), r.transform, r.crs, date


def landcover():
    """The 12 10 m boxes merged: class index per cell (255 where no data), transform."""
    files = sorted((ROOT / "data/raw/grids/10m").glob("landcover_*.tif"))
    srcs = [rasterio.open(f) for f in files]
    names = [d.split(":", 1)[1] for d in srcs[0].descriptions]
    assert names == [n for n, _ in LANDCOVER], names
    arr, t = merge(srcs, nodata=np.nan)
    for s in srcs:
        s.close()
    known = np.isfinite(arr).any(0)
    cls = np.where(known, np.nanargmax(np.where(np.isfinite(arr), arr, -1), axis=0), 255).astype(np.uint8)
    return cls, t


def zones():
    """flood_river and wildfire in-zone shares on the 50 m hazard export: (2xHxW float32, transform)."""
    with rasterio.open(ROOT / "data/raw/grids/hazards_50m.tif") as r:
        d = list(r.descriptions)
        z = np.stack([r.read(d.index("flood_river:in_zone") + 1), r.read(d.index("wildfire:in_zone") + 1)])
        return np.nan_to_num(z), r.transform


def ramp(v, colours):
    """Values in 0..1 to RGB along evenly spaced colour stops."""
    c = np.array([rgb(h) for h in colours], np.float32)
    x = np.clip(v, 0, 1) * (len(c) - 1)
    i = np.minimum(x.astype(int), len(c) - 2)
    f = (x - i)[..., None]
    return c[i] * (1 - f) + c[i + 1] * f


def grid_layers(geoms):
    """Each DATA layer read once: id -> (values HxW, transform, how, extra). Missing files are skipped.
    ramp/depth: extra is the (lo, hi) colour range from values inside the boundary;
    classes: values are the class index (-1 none), extra the [(name, colour)] list."""
    out = {}
    for lid, _, _, fname, band, how, pal, _, _ in DATA:
        path = ROOT / f"data/raw/grids/{fname}.tif"
        if not path.exists():
            print(f"  {lid}: {path.name} missing, skipped")
            continue
        with rasterio.open(path) as r:
            d = list(r.descriptions)
            inside = rasterize(geoms, r.shape, transform=r.transform, fill=0, default_value=1).astype(bool)
            if how == "classes":
                names = [n for n in pal if f"{band}{n}" in d]
                shares = np.stack([np.nan_to_num(r.read(d.index(f"{band}{n}") + 1)) for n in names])
                v = np.where(shares.max(0) > 0, shares.argmax(0), -1).astype(np.float32)
                out[lid] = (v, r.transform, how, [(n, pal[n]) for n in names])
                continue
            v = r.read(d.index(band) + 1).astype(np.float32)
        ok = np.isfinite(v) & inside & ((v > 0) if how == "depth" else True)
        lo, hi = (0.0, float(np.percentile(v[ok], 99))) if how == "depth" else tuple(float(x) for x in np.percentile(v[ok], [2, 98]))
        if hi <= lo:
            hi = lo + 1e-6
        out[lid] = (v, r.transform, how, (lo, hi))
    return out


def grid_image(layer, pal, base, shape, dst_t):
    """One DATA layer over the grey base, on a tile."""
    v, t, how, extra = layer
    if how == "classes":
        k = warp(v, t, "EPSG:4326", shape, dst_t, Resampling.nearest, fill=-1)
        cols = np.array([rgb(c) for _, c in extra] + [(0, 0, 0)], np.float32)
        show = (k >= 0)[..., None]
        return np.where(show, base * (1 - DATA_ALPHA) + cols[k.astype(int)] * DATA_ALPHA, base)
    w = warp(v, t, "EPSG:4326", shape, dst_t, Resampling.bilinear, fill=np.nan)
    lo, hi = extra
    show = (np.isfinite(w) & ((w > 0.01) if how == "depth" else True))[..., None]
    col = ramp((np.nan_to_num(w) - lo) / (hi - lo), RAMPS[pal])
    return np.where(show, base * (1 - DATA_ALPHA) + col * DATA_ALPHA, base)


def warp(src, src_t, src_crs, shape, dst_t, how, fill=0):
    out = np.full(shape, fill, src.dtype)
    if src.dtype.kind == "f":
        reproject(src, out, src_transform=src_t, src_crs=src_crs, dst_transform=dst_t, dst_crs="EPSG:4326",
                  resampling=how, src_nodata=np.nan, dst_nodata=fill)
        return out
    out = np.zeros(shape, src.dtype)
    reproject(src, out, src_transform=src_t, src_crs=src_crs, dst_transform=dst_t, dst_crs="EPSG:4326",
              resampling=how)
    return out


def shapely_bounds(geoms):
    """lon/lat bounds (w, s, e, n) of GeoJSON polygons."""
    pts = [c for g in geoms for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]) for ring in poly for c in ring]
    xs, ys = [c[0] for c in pts], [c[1] for c in pts]
    return min(xs), min(ys), max(xs), max(ys)


def main():
    terrain = json.loads((WEB / "terrain.json").read_text())
    wms = json.loads((WEB / "basemap.json").read_text())["imagery"]["wms"]
    lon = lambda x: wms["lon0"] + x * wms["lonPerM"]
    lat = lambda z: wms["lat0"] - z * wms["latPerM"]
    x0, z0, C = terrain["x0"], terrain["z0"], terrain["cell"]
    span = lambda t: (x0 + t["i0"] * C, z0 + t["j0"] * C, (t["nx"] - 1) * C, (t["nz"] - 1) * C)
    tiles = terrain["tiles"]

    boundary = json.loads((ROOT / "data/boundary/city.geojson").read_text())
    geoms = [f["geometry"] for f in boundary.get("features", [boundary])]
    finds_path = ROOT / "model/finds.geojson"
    finds = [(f["geometry"], f["properties"]["class"]) for f in json.loads(finds_path.read_text())["features"]] if finds_path.exists() else []
    find_classes = [c for c in FIND_COLOURS if any(k == c for _, k in finds)]

    s2 = {k: scene(k) for k in SCENES}
    lc, lc_t = landcover()
    zn, zn_t = zones()
    lut = np.array([rgb(c) for _, c in LANDCOVER] + [(0, 0, 0)] * (256 - len(LANDCOVER)), np.uint8)
    lut[255] = (60, 60, 60)

    grids = grid_layers(geoms)
    data = [row for row in DATA if row[0] in grids]
    sets = {k: [] for k in [*SCENES, "landcover", "finds"] + [row[0] for row in data]}
    gx0, gy0, gx1, gy1 = shapely_bounds(geoms)
    written = set()
    for t in tiles:
        bx0, bz0, w, h = span(t)
        stem = Path(t["file"]).stem
        entry = {k: {} for k in sets}
        # the ring beyond the city (the pipeline's ground_margin_m) gets the coarse level only
        in_city = lon(bx0) < gx1 and lon(bx0 + w) > gx0 and lat(bz0 + h) < gy1 and lat(bz0) > gy0
        for level, size, quality in (LEVELS if in_city else LEVELS[:1]):
            sc = size / max(w, h)
            pw, ph = max(1, round(w * sc)), max(1, round(h * sc))
            dst_t = Affine(w * wms["lonPerM"] / pw, 0, lon(bx0), 0, -h * wms["latPerM"] / ph, lat(bz0))
            inside = rasterize(geoms, (ph, pw), transform=dst_t, fill=0, default_value=1).astype(bool)
            shade = np.where(inside, 1.0, DIM)[..., None]
            imgs = {}
            for k, (arr, st, crs, _) in s2.items():
                im = np.stack([warp(arr[b], st, crs, (ph, pw), dst_t, Resampling.bilinear) for b in range(3)], -1)
                # true colour is dark (TCI maps reflectance 0-0.4 to 0-255): brightened for display only
                imgs[k] = 255 * np.clip(im.astype(np.float32) / 255 * GAIN, 0, 1) ** GAMMA
            imgs["landcover"] = lut[warp(lc, lc_t, "EPSG:4326", (ph, pw), dst_t, Resampling.nearest)].astype(np.float32)
            # finds: the 2025 scene in grey, the zones tinted, the finds on top
            g = imgs[MODEL_SCENE].mean(-1, keepdims=True) * 0.8 + 30
            im = np.repeat(g, 3, -1)
            for b, tint, a in ((1, FIRE_TINT, 0.25), (0, FLOOD_TINT, 0.5)):
                z = warp(zn[b], zn_t, "EPSG:4326", (ph, pw), dst_t, Resampling.nearest)[..., None] >= 0.5
                im = np.where(z, im * (1 - a) + np.array(tint) * a, im)
            for c in find_classes:
                f = rasterize([g for g, k in finds if k == c], (ph, pw), transform=dst_t, fill=0, default_value=1, all_touched=True).astype(bool)
                im[f] = rgb(FIND_COLOURS[c])
            imgs["finds"] = im
            if level == LEVELS[0][0]:   # the grids are 50 m or coarser: one level is plenty
                base = np.repeat(imgs[MODEL_SCENE].mean(-1, keepdims=True) * 0.55 + 70, 3, -1)
                for row in data:
                    imgs[row[0]] = grid_image(grids[row[0]], row[6], base, (ph, pw), dst_t)
            for k, im in imgs.items():
                rel = f"model/{k}/{level}/{stem}.jpg"
                p = WEB / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                Image.fromarray(np.clip(im * shade, 0, 255).astype(np.uint8)).save(p, quality=quality)
                entry[k][level] = {"file": rel, "w": pw, "h": ph}
                written.add(p)
        for k in sets:
            sets[k].append(entry[k])

    lc_calls = calls("export_grid", "10 m ESA WorldCover")
    buildings_call = (calls("export_grid", "building height") or [None])[-1]
    meta = {"levels": [l for l, _, _ in LEVELS], "boundary": BOUNDARY_CALL, "dim_outside": DIM, "sets": [
        *({"id": k, "name": f"Sentinel-2 {date[:4]}", "receipts": [SCENES[k]],
           "about": (f"The image the bonus model reads: Sentinel-2 L2A true colour, 10 m, {date}." if k == MODEL_SCENE
                     else f"Sentinel-2 L2A true colour, 10 m, {date}: against {s2[MODEL_SCENE][3][:4]}, land newly bare is a building site."),
           "attribution": "Copernicus Sentinel-2 data (modified), via PangeAI find_scenes"}
          for k, (_, _, _, date) in sorted(s2.items(), key=lambda kv: kv[1][3], reverse=True)),
        {"id": "landcover", "name": "Land cover 10 m", "receipts": lc_calls,
         "about": "ESA WorldCover 2021, the class with the largest share of each 10 m cell: the model's teacher.",
         "attribution": "ESA WorldCover 2021 v200 (CC BY 4.0), via PangeAI export_grid",
         "legend": [{"name": n, "color": c} for n, c in LANDCOVER if n not in ("snow and ice", "mangroves", "moss and lichen")]},
        {"id": "finds", "name": "Model finds", "receipts": [SCENES[MODEL_SCENE], HAZARDS_CALL],
         "about": f"{len(finds)} finds of the model (model/finds.geojson) in the worst-case river-flood and wildfire zones.",
         "attribution": "Copernicus Sentinel-2; JRC flood hazard v2.1; Global WUI 2020; via PangeAI",
         "legend": [*({"name": FIND_NAMES[c], "color": FIND_COLOURS[c]} for c in find_classes), {"name": "river flood 1-in-500 zone", "color": "#2878ff"},
                    {"name": "wildfire zone", "color": "#ff7814"}]},
    ]}
    for lid, group, name, fname, band, how, pal, unit, about in data:
        s = {"id": lid, "group": group, "name": name, "about": about, "levels": [LEVELS[0][0]],
             "receipts": [c for c in [GRIDS[fname] or buildings_call] if c],
             "attribution": f"PangeAI export_grid, layer {band.rstrip(':')}"}
        g = grids[lid]
        if how == "classes":
            s["legend"] = [{"name": n, "color": c} for n, c in g[3]]
        else:
            s["ramp"] = {"colors": RAMPS[pal], "min": g[3][0], "max": g[3][1], "unit": unit}
        meta["sets"].append(s)
    for s in meta["sets"]:
        s["tiles"] = sets[s["id"]]
    for p in OUT.glob("*/*/*.jpg"):     # images of a level a tile no longer has
        if p not in written:
            p.unlink()
    (OUT / "layers.json").write_text(json.dumps(meta))
    size = sum(p.stat().st_size for p in OUT.rglob("*.jpg"))
    print(f"{len(tiles)} tiles x {len(sets)} sets, {size / 1e6:.1f} MB -> {OUT.relative_to(ROOT)}")
    twin_finds.main()       # the finds as shapes for the model panel: Sentinel-2 ...
    twin_finds.main("_hr")  # ... and the high-res model on the aerial photos
    # the server prefers precompressed copies (pipeline compress): drop any older than its file, or the
    # browser gets the old data; ./cli.sh twinlayers then compresses again
    for f in OUT.rglob("*"):
        if f.suffix in (".br", ".gz"):
            src = f.with_suffix("")
            if src.exists() and f.stat().st_mtime < src.stat().st_mtime:
                f.unlink()


if __name__ == "__main__":
    main()
