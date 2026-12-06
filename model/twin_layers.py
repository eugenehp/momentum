#!/usr/bin/env python3
"""The bonus model's data as extra basemaps in the twin: one image per terrain tile, picked in the
twin's Map / Satellite / Hybrid switch.

    /tmp/simcity-venv/bin/python -I model/twin_layers.py      (needs numpy, rasterio, pillow)

Writes twin/web/data/potsdam/model/layers.json and model/<set>/<level>/t_<i>_<j>.jpg, cut to the
terrain tiles exactly as the pipeline's aerial imagery is (twin/crates/pipeline/src/basemap.rs):
pixel row 0 is a tile's northern edge, column 0 its western edge. The city frame is linear in
lon/lat (geom.rs Proj), so each tile is a lon/lat rectangle.

Sets, each with its receipts:
  s2_2025    Sentinel-2 true colour, 2025-07-01 (find_scenes 6c597a14529ecf56), the model's input
  s2_2021    Sentinel-2 true colour, 2021-09-03 (find_scenes b0e5af4ee0ff9711), for building sites
  landcover  ESA WorldCover 2021 at 10 m, the class with the largest share (12 export_grid boxes)
  finds      the 2025 scene greyed, the river-flood and wildfire zones (export_grid 3006536abf963ada)
             tinted, and the model's finds (model/finds.geojson) on top
Outside the city boundary (find_place 39e8dfc8fa4b7d2c) everything is dimmed.
"""
import json
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.features import rasterize
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "twin/web/data/potsdam"
OUT = WEB / "model"
CACHE = ROOT / "model/cache"                 # git-ignored
LEVELS = [("lo", 256, 80), ("hi", 512, 84)]  # longest tile side in pixels, JPEG quality
DIM = 0.45                                   # brightness outside the boundary
GAIN, GAMMA = 1.7, 0.85                      # Sentinel-2 display stretch

SCENES = {"s2_2025": "6c597a14529ecf56", "s2_2021": "b0e5af4ee0ff9711"}
HAZARDS_CALL = "3006536abf963ada"
BOUNDARY_CALL = "39e8dfc8fa4b7d2c"

# ESA WorldCover's own colours, in the band order of the land_cover export
LANDCOVER = [
    ("tree cover", "#006400"), ("shrubland", "#ffbb22"), ("grassland", "#ffff4c"), ("cropland", "#f096ff"),
    ("built-up", "#fa0000"), ("bare", "#b4b4b4"), ("snow and ice", "#f0f0f0"), ("water", "#0064c8"),
    ("wetland", "#0096a0"), ("mangroves", "#00cf75"), ("moss and lichen", "#fae6a0"),
]
FLOOD_TINT, FIRE_TINT, FIND_COLOUR = (40, 120, 255), (255, 120, 20), (255, 0, 200)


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


def scene(key, bounds):
    """A scene clipped to the bounds (lon/lat), kept in its own CRS: (array 3xHxW, transform, crs, date)."""
    cid = SCENES[key]
    s = json.loads((ROOT / f"log/raw/{cid}.json").read_text())["reply"]["payload"]["scene"]
    path = CACHE / f"{key}_{s['date']}.tif"
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        with rasterio.open("/vsicurl/" + s["href"]) as src:
            b = transform_bounds("EPSG:4326", src.crs, *bounds, densify_pts=21)
            win = from_bounds(*b, transform=src.transform).round_offsets().round_lengths()
            arr = src.read([1, 2, 3], window=win, boundless=True, fill_value=0)
            prof = dict(driver="GTiff", width=arr.shape[2], height=arr.shape[1], count=3, dtype="uint8",
                        crs=src.crs, transform=src.window_transform(win), compress="deflate")
        with rasterio.open(path, "w", **prof) as dst:
            dst.write(arr)
    with rasterio.open(path) as r:
        return r.read(), r.transform, r.crs, s["date"]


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


def warp(src, src_t, src_crs, shape, dst_t, how):
    out = np.zeros(shape, src.dtype)
    reproject(src, out, src_transform=src_t, src_crs=src_crs, dst_transform=dst_t, dst_crs="EPSG:4326",
              resampling=how)
    return out


def main():
    terrain = json.loads((WEB / "terrain.json").read_text())
    wms = json.loads((WEB / "basemap.json").read_text())["imagery"]["wms"]
    lon = lambda x: wms["lon0"] + x * wms["lonPerM"]
    lat = lambda z: wms["lat0"] - z * wms["latPerM"]
    x0, z0, C = terrain["x0"], terrain["z0"], terrain["cell"]
    span = lambda t: (x0 + t["i0"] * C, z0 + t["j0"] * C, (t["nx"] - 1) * C, (t["nz"] - 1) * C)
    tiles = terrain["tiles"]
    xs = [span(t) for t in tiles]
    bounds = (lon(min(a for a, _, _, _ in xs)), lat(max(b + h for _, b, _, h in xs)),
              lon(max(a + w for a, _, w, _ in xs)), lat(min(b for _, b, _, _ in xs)))

    boundary = json.loads((ROOT / "data/boundary/city.geojson").read_text())
    geoms = [f["geometry"] for f in boundary.get("features", [boundary])]
    finds_path = ROOT / "model/finds.geojson"
    finds = [f["geometry"] for f in json.loads(finds_path.read_text())["features"]] if finds_path.exists() else []

    s2 = {k: scene(k, bounds) for k in SCENES}
    lc, lc_t = landcover()
    zn, zn_t = zones()
    lut = np.array([rgb(c) for _, c in LANDCOVER] + [(0, 0, 0)] * (256 - len(LANDCOVER)), np.uint8)
    lut[255] = (60, 60, 60)

    sets = {k: [] for k in ["s2_2025", "s2_2021", "landcover", "finds"]}
    for t in tiles:
        bx0, bz0, w, h = span(t)
        stem = Path(t["file"]).stem
        entry = {k: {} for k in sets}
        for level, size, quality in LEVELS:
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
            g = imgs["s2_2025"].mean(-1, keepdims=True) * 0.8 + 30
            im = np.repeat(g, 3, -1)
            for b, tint, a in ((1, FIRE_TINT, 0.25), (0, FLOOD_TINT, 0.5)):
                z = warp(zn[b], zn_t, "EPSG:4326", (ph, pw), dst_t, Resampling.nearest)[..., None] >= 0.5
                im = np.where(z, im * (1 - a) + np.array(tint) * a, im)
            if finds:
                f = rasterize(finds, (ph, pw), transform=dst_t, fill=0, default_value=1, all_touched=True).astype(bool)
                im[f] = FIND_COLOUR
            imgs["finds"] = im
            for k, im in imgs.items():
                rel = f"model/{k}/{level}/{stem}.jpg"
                p = WEB / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                Image.fromarray(np.clip(im * shade, 0, 255).astype(np.uint8)).save(p, quality=quality)
                entry[k][level] = {"file": rel, "w": pw, "h": ph}
        for k in sets:
            sets[k].append(entry[k])

    lc_calls = calls("export_grid", "10 m ESA WorldCover")
    meta = {"sets": [
        {"id": "s2_2025", "name": "Sentinel-2 2025", "receipts": [SCENES["s2_2025"]],
         "about": f"The image the bonus model reads: Sentinel-2 L2A true colour, 10 m, {s2['s2_2025'][3]}.",
         "attribution": "Copernicus Sentinel-2 data (modified), via PangeAI find_scenes"},
        {"id": "s2_2021", "name": "Sentinel-2 2021", "receipts": [SCENES["s2_2021"]],
         "about": f"The same place on {s2['s2_2021'][3]}: land bare in 2025 but not built in 2021 is a building site.",
         "attribution": "Copernicus Sentinel-2 data (modified), via PangeAI find_scenes"},
        {"id": "landcover", "name": "Land cover 10 m", "receipts": lc_calls,
         "about": "ESA WorldCover 2021, the class with the largest share of each 10 m cell: the model's teacher.",
         "attribution": "ESA WorldCover 2021 v200 (CC BY 4.0), via PangeAI export_grid",
         "legend": [{"name": n, "color": c} for n, c in LANDCOVER if n not in ("snow and ice", "mangroves", "moss and lichen")]},
        {"id": "finds", "name": "Model finds", "receipts": [SCENES["s2_2025"], HAZARDS_CALL],
         "about": f"{len(finds)} finds of the model (model/finds.geojson) in the worst-case river-flood and wildfire zones.",
         "attribution": "Copernicus Sentinel-2; JRC flood hazard v2.1; Global WUI 2020; via PangeAI",
         "legend": [{"name": "model find", "color": "#ff00c8"}, {"name": "river flood 1-in-500 zone", "color": "#2878ff"},
                    {"name": "wildfire zone", "color": "#ff7814"}]},
    ], "levels": [l for l, _, _ in LEVELS], "boundary": BOUNDARY_CALL, "dim_outside": DIM}
    for s in meta["sets"]:
        s["tiles"] = sets[s["id"]]
    (OUT / "layers.json").write_text(json.dumps(meta))
    size = sum(p.stat().st_size for p in OUT.rglob("*.jpg"))
    print(f"{len(tiles)} tiles x {len(sets)} sets x {len(LEVELS)} levels, {size / 1e6:.1f} MB -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
