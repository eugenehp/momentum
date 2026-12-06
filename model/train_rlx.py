#!/usr/bin/env python3
"""Bonus model, rlx: what stands in Potsdam's hazard zones, from Sentinel-2 alone, by class.

    ./cli.sh model          (/tmp/simcity-venv/bin/python -I model/train_rlx.py [--steps N] [--device metal])

Needs pyrlx (the RLX compiler's Python bindings, built from ../rlx with Metal) besides numpy, scipy,
rasterio, shapely, h3 and pillow.

1. Input: two Sentinel-2 L2A true-colour scenes from PangeAI find_scenes, on one 10 m grid
   (data/raw/scenes/, ./cli.sh sentinel): 2025-07-01 (receipt 6c597a14529ecf56) and 2021-09-03
   (b0e5af4ee0ff9711). Six channels a pixel; the older scene lets the model see what changed.
2. Labels, at 10 m: PangeAI building footprints (export_features 0bbec20fe355bb6d) and ESA WorldCover
   2021 at 10 m (12 export_grid boxes, ece0443d8bdfb412 ... 1608e6ea18d25b2f):
     water | building (>= 35 % of the pixel under a footprint) | liveable: paved, streets and yards
     (built-up, no roof) | building site (bare ground) | trees | grass and parks (grass, shrub,
     wetland) | cropland
   The labels teach only; the model sees the pixels and nothing else.
3. Model: a small U-Net (3 x 3 convolutions, two poolings, skips; ~60k weights) built as an rlx graph
   and trained with rlx's Trainer (AdamW, cosine schedule, class-weighted cross-entropy) on 64 x 64
   patches. Tested on 1 km blocks it never saw (every fifth, by position).
4. Finds: pixels of building, building site, liveable and green (trees, grass, parks near homes) the
   model is sure of (p >= 0.8), inside the worst-case river-flood or wildfire zone (export_grid
   3006536abf963ada) and the city, cut into 200 m squares; each piece of 0.25 ha or more (buildings
   0.1 ha) is one find in model/finds.geojson, with its class, confidence, area, zones and the H3
   resolution-10 hexagons it covers (the twin's and the design's hexes).
5. Self-check (model/report.json): each find is held against data the model never saw: PangeAI
   building footprints and GHSL built surface (export_grid 7c8cc0f11d6ada25) for built classes,
   PangeAI greenness (NDVI 2024) and tree height for green ones.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import h3
import numpy as np
import rasterio
import shapely
from PIL import Image
from rasterio.features import rasterize, shapes as raster_shapes
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject, transform_geom
from scipy import ndimage
from shapely.geometry import box, mapping, shape

import pyrlx

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "model"
SCENES = json.loads((HERE / "scenes.json").read_text())
INPUTS = ["s2_2025", "s2_2021"]
BUILDINGS_CALL, CONTEXT_CALL, HAZARDS_CALL = "0bbec20fe355bb6d", "7c8cc0f11d6ada25", "3006536abf963ada"

CLASSES = ["water", "building", "liveable", "building site", "trees", "grass and parks", "cropland"]
WATER, BUILDING, LIVEABLE, SITE, TREES, GRASS, CROP = range(7)
# what a find can be: (name, classes, min area in ha); green only near homes (a park, not a forest)
FIND_CLASSES = [("building", [BUILDING], 0.1), ("liveable", [LIVEABLE], 0.25), ("building site", [SITE], 0.25),
                ("park", [TREES, GRASS], 0.25)]
NEAR_HOMES_M = 150            # a green find has a building or liveable pixel this near
P_SURE = 0.8
TILE_M = 200                  # finds are cut into 200 m squares
H3_RES = 10
ROOF_SHARE = 0.35
BATCH = 16
WIDTH = [16, 32, 64]
# the two inputs: Sentinel-2 at 10 m (2025 and 2021, 6 channels), or the LGB's aerial photos at 2 m
# (model/aerial.py, 3 channels): metres a pixel, patch size, file suffix
SOURCES = {"s2": (10, 64, ""), "dop": (2, 128, "_hr")}
PIX_M, PATCH, SUFFIX = SOURCES["s2"]
BLOCK = 100                   # 1 km test blocks, in pixels
S = 1                         # pixels per 10 m
rng = np.random.default_rng(7)


# ---------------------------------------------------------------- data
def scene(key):
    cid = SCENES[key]
    date = json.loads((ROOT / f"log/raw/{cid}.json").read_text())["reply"]["payload"]["scene"]["date"]
    with rasterio.open(ROOT / f"data/raw/scenes/{key}_{date}.tif") as r:
        return r.read(), r.transform, r.crs, date


def to_grid(src, src_t, src_crs, shape_, dst_t, dst_crs, how=Resampling.nearest, fill=np.nan):
    out = np.full(shape_, fill, np.float32)
    reproject(src.astype(np.float32), out, src_transform=src_t, src_crs=src_crs, dst_transform=dst_t,
              dst_crs=dst_crs, resampling=how, src_nodata=np.nan, dst_nodata=fill)
    return out


def labels(shape_, t, crs):
    """Class per pixel (-1: unknown) and the share of each pixel under a building footprint, at 10 m
    (shape_ and t are the 10 m grid's; the 2 m model gets its own roofs, see fine_labels)."""
    srcs = [rasterio.open(f) for f in sorted((ROOT / "data/raw/grids/10m").glob("landcover_*.tif"))]
    names = [d.split(":", 1)[1] for d in srcs[0].descriptions]
    arr, lt = merge(srcs, nodata=np.nan)
    for s in srcs:
        s.close()
    known = np.isfinite(arr).any(0)
    lc = np.where(known, np.nanargmax(np.where(np.isfinite(arr), arr, -1), axis=0), -1).astype(np.float32)
    lc = to_grid(lc, lt, "EPSG:4326", shape_, t, crs, fill=-1)
    wc = {n: i for i, n in enumerate(names)}

    # footprint share at 2 m, averaged to 10 m
    feats = json.loads((ROOT / "data/raw/features/buildings.geojson").read_text())["features"]
    geoms = [transform_geom("EPSG:4326", crs, f["geometry"]) for f in feats if f.get("geometry")]
    fine = rasterize(geoms, (shape_[0] * 5, shape_[1] * 5), transform=t * Affine.scale(0.2), fill=0, default_value=1, dtype="uint8")
    roof = fine.reshape(shape_[0], 5, shape_[1], 5).mean((1, 3))

    y = np.full(shape_, -1, np.int8)
    for name, cls in [("water", WATER), ("tree cover", TREES), ("grassland", GRASS), ("shrubland", GRASS),
                      ("wetland", GRASS), ("cropland", CROP), ("bare", SITE), ("built-up", LIVEABLE)]:
        y[lc == wc[name]] = cls
    y[(roof >= ROOF_SHARE) & (y != WATER)] = BUILDING
    return y, roof, len(feats)


def fine_labels(y10, shape_, t, crs):
    """The 10 m labels at S pixels per 10 m, roofs drawn again at the fine pixel size."""
    y = np.repeat(np.repeat(y10, S, 0), S, 1)[:shape_[0], :shape_[1]]
    feats = json.loads((ROOT / "data/raw/features/buildings.geojson").read_text())["features"]
    geoms = [transform_geom("EPSG:4326", crs, f["geometry"]) for f in feats if f.get("geometry")]
    roof = rasterize(geoms, shape_, transform=t, fill=0, default_value=1, dtype="uint8")
    y[(y == BUILDING) & (roof == 0)] = LIVEABLE   # a 10 m roof pixel is partly yard
    y[(roof == 1) & (y != WATER)] = BUILDING
    return y, roof


def coarse(a):
    """A fine-pixel array at 10 m (the block max), for what the 10 m grids say."""
    H, W = a.shape
    h, w = -(-H // S), -(-W // S)
    p = np.zeros((h * S, w * S), a.dtype)
    p[:H, :W] = a
    return p.reshape(h, S, w, S).max((1, 3))


def held_out_mask(shape_):
    bj = (np.arange(shape_[0]) // BLOCK)[:, None]
    bi = (np.arange(shape_[1]) // BLOCK)[None, :]
    return (bi + 2 * bj) % 5 == 0


# ---------------------------------------------------------------- the model, as an rlx graph
def unet(batch, cin, ncls):
    """Logits [batch*H*W, ncls] and their params' initial values."""
    g = pyrlx.Graph("unet")
    x = g.input("x", [batch, cin, PATCH, PATCH])
    init = {}

    def conv(h, name, ci, co, k=3):
        w = g.param(f"{name}.w", [co, ci, k, k])
        b = g.param(f"{name}.b", [1, co, 1, 1])
        init[f"{name}.w"] = (rng.standard_normal((co, ci, k, k)) * np.sqrt(2 / (ci * k * k))).astype(np.float32)
        init[f"{name}.b"] = np.zeros((1, co, 1, 1), np.float32)
        return g.add(g.conv2d(h, w, kernel_size=[k, k], padding=[k // 2, k // 2]), b)

    def block(h, name, ci, co):
        h = g.relu(conv(h, f"{name}a", ci, co))
        return g.relu(conv(h, f"{name}b", co, co))

    def up2(h, c, size):
        # nearest 2x upsampling from reshape and concat (rlx differentiates both; resize_nearest_2x has no VJP)
        h = g.reshape(h, [batch, c, size, 1, size, 1])
        h = g.concat([h, h], 3)
        h = g.concat([h, h], 5)
        return g.reshape(h, [batch, c, size * 2, size * 2])

    c0, c1, c2 = WIDTH
    e0 = block(x, "e0", cin, c0)
    e1 = block(g.max_pool2d(e0, [2, 2]), "e1", c0, c1)
    m = block(g.max_pool2d(e1, [2, 2]), "m", c1, c2)
    d1 = block(g.concat([up2(m, c2, PATCH // 4), e1], 1), "d1", c2 + c1, c1)
    d0 = block(g.concat([up2(d1, c1, PATCH // 2), e0], 1), "d0", c1 + c0, c0)
    logits = conv(d0, "head", c0, ncls, k=1)
    flat = g.reshape(g.transpose(logits, [0, 2, 3, 1]), [batch * PATCH * PATCH, ncls])
    return g, flat, init


def train_graph(cin, ncls):
    g, flat, init = unet(BATCH, cin, ncls)
    t = g.input("y", [BATCH * PATCH * PATCH, ncls])   # one-hot, scaled by class weight (0: ignore)
    # weighted cross-entropy, -sum(t * log softmax(z)) averaged over the pixels; written out because rlx's
    # softmax_cross_entropy_with_logits takes class indices, not weighted targets
    logp = g.log(g.clamp(g.softmax(flat, -1), 1e-7, 1.0))
    g.set_outputs([g.mul(g.mean(g.sum(g.mul(t, logp), [1]), [0]), g.constant(-1.0))])
    return g, init


def infer_graph(cin, ncls):
    g, flat, _ = unet(BATCH, cin, ncls)
    g.set_outputs([g.softmax(flat, -1)])
    return g


# ---------------------------------------------------------------- training and prediction
def patches(x, y, ok, weights):
    """A batch of patches inside training blocks: inputs [B, C, P, P], weighted one-hot targets."""
    H, W = y.shape
    xs, ts = [], []
    while len(xs) < BATCH:
        bj, bi = rng.integers(0, H // BLOCK), rng.integers(0, W // BLOCK)
        if (bi + 2 * bj) % 5 == 0:
            continue
        j = bj * BLOCK + rng.integers(0, BLOCK - PATCH + 1)
        i = bi * BLOCK + rng.integers(0, BLOCK - PATCH + 1)
        yy = y[j:j + PATCH, i:i + PATCH]
        if (yy >= 0).mean() < 0.5:
            continue
        xx = x[:, j:j + PATCH, i:i + PATCH]
        if rng.random() < 0.5:
            xx, yy = xx[:, :, ::-1], yy[:, ::-1]
        if rng.random() < 0.5:
            xx, yy = xx[:, ::-1, :], yy[::-1, :]
        k = rng.integers(0, 4)
        xx, yy = np.rot90(xx, k, (1, 2)), np.rot90(yy, k)
        xs.append(xx)
        ts.append(yy)
    yb = np.stack(ts).reshape(-1)
    t = np.zeros((yb.size, len(CLASSES)), np.float32)
    m = yb >= 0
    t[np.nonzero(m)[0], yb[m]] = weights[yb[m]]
    return {"x": np.ascontiguousarray(np.stack(xs), np.float32), "y": t}


def predict(sess, x):
    """Class and confidence per pixel: PATCH px tiles, the middle kept (PATCH/8 px of context each side)."""
    C, H, W = x.shape
    m = PATCH // 8
    step = PATCH - 2 * m
    xp = np.pad(x, ((0, 0), (m, m + step), (m, m + step)), mode="reflect")
    cls = np.zeros((H + step, W + step), np.uint8)
    conf = np.zeros((H + step, W + step), np.float16)
    pos = [(j, i) for j in range(0, H, step) for i in range(0, W, step)]
    for s in range(0, len(pos), BATCH):
        chunk = pos[s:s + BATCH]
        xb = np.zeros((BATCH, C, PATCH, PATCH), np.float32)
        for k, (j, i) in enumerate(chunk):
            xb[k] = xp[:, j:j + PATCH, i:i + PATCH]
        p = np.asarray(sess.run({"x": xb})[0]).reshape(BATCH, PATCH, PATCH, -1)[:, m:m + step, m:m + step]
        c, q = p.argmax(-1), p.max(-1)
        for k, (j, i) in enumerate(chunk):
            cls[j:j + step, i:i + step] = c[k]
            conf[j:j + step, i:i + step] = q[k]
    return cls[:H, :W], conf[:H, :W].astype(np.float32)


# ---------------------------------------------------------------- finds
def zones_on(shape_, t, crs):
    with rasterio.open(ROOT / "data/raw/grids/hazards_50m.tif") as r:
        d = list(r.descriptions)
        z = {n: to_grid(np.nan_to_num(r.read(d.index(f"{n}:in_zone") + 1)), r.transform, r.crs, shape_, t, crs, fill=0) >= 0.5
             for n in ("flood_river", "wildfire")}
    with rasterio.open(ROOT / "data/raw/grids/context_50m.tif") as r:
        d = list(r.descriptions)
        ctx = {n: to_grid(r.read(d.index(n) + 1), r.transform, r.crs, shape_, t, crs, how=Resampling.bilinear)
               for n in ("built_surface", "greenness", "tree_height")}
    return z, ctx


def hexes(geom):
    """H3 resolution-10 cells the find overlaps (lon/lat polygon); at least the one at its centre."""
    cells = set()
    for part in getattr(geom, "geoms", [geom]):
        try:
            cells |= set(h3.h3shape_to_cells_experimental(h3.geo_to_h3shape(mapping(part)), H3_RES, "overlap"))
        except Exception:
            cells |= set(h3.h3shape_to_cells(h3.geo_to_h3shape(mapping(part)), H3_RES))
    if not cells:
        c = geom.representative_point()
        cells.add(h3.latlng_to_cell(c.y, c.x, H3_RES))
    return sorted(cells)


def up(a10, shape_):
    """A 10 m array at the fine pixel size."""
    return np.repeat(np.repeat(a10, S, 0), S, 1)[:shape_[0], :shape_[1]] if S > 1 else a10


def finds(cls, conf, t, crs, zones, ctx, roof, city):
    """zones and ctx are on the 10 m grid; cls, conf, roof and city at the fine pixel size."""
    H, W = cls.shape
    near = ndimage.binary_dilation(coarse(np.isin(cls, [BUILDING, LIVEABLE]) & (conf >= P_SURE)), iterations=NEAR_HOMES_M // 10)
    inzone = up(zones["flood_river"] | zones["wildfire"], (H, W)) & city
    tile_px = TILE_M // PIX_M
    tile = ((np.arange(H)[:, None] // tile_px) * (W // tile_px + 1) + np.arange(W)[None, :] // tile_px).astype(np.int64)
    px_ha = PIX_M * PIX_M / 1e4
    out = []
    for name, cs, min_ha in FIND_CLASSES:
        m = np.isin(cls, cs) & (conf >= P_SURE) & inzone
        if name == "park":
            m &= up(near, (H, W))
        m = ndimage.binary_opening(m, iterations=1)
        lab, n = ndimage.label(m)
        flat = np.flatnonzero(m)
        key = lab.ravel()[flat].astype(np.int64) * (int(tile.max()) + 1) + tile.ravel()[flat]
        order = np.argsort(key, kind="stable")
        ids, starts, counts = np.unique(key[order], return_index=True, return_counts=True)
        for u in np.nonzero(counts >= min_ha / px_ha)[0]:
            px = flat[order[starts[u]:starts[u] + counts[u]]]
            jj, ii = np.unravel_index(px, m.shape)
            j10, i10 = jj // S, ii // S
            j0, j1, i0, i1 = jj.min(), jj.max() + 1, ii.min(), ii.max() + 1
            sub = np.zeros((j1 - j0, i1 - i0), np.uint8)
            sub[jj - j0, ii - i0] = 1
            st = t * Affine.translation(i0, j0)
            g = shapely.union_all([shape(transform_geom(crs, "EPSG:4326", gm)) for gm, v in raster_shapes(sub, sub.astype(bool), transform=st) if v])
            zs = [z for z in ("flood_river", "wildfire") if zones[z][j10, i10].mean() >= 0.5]
            if not zs:
                continue
            out.append({"geometry": g, "class": name, "confidence": round(float(conf[jj, ii].mean()), 3),
                        "area_ha": round(len(px) * px_ha, 2), "zones": zs, "px": (j10, i10),
                        "roof_share": round(float(roof[jj, ii].mean()), 3),
                        "ghsl": float(np.nanmean(ctx["built_surface"][j10, i10])) * 4,   # per 50 m cell -> per ha
                        "ndvi": float(np.nanmean(ctx["greenness"][j10, i10])),
                        "tree_m": float(np.nanmean(ctx["tree_height"][j10, i10]))})
    return out


def num(v, digits):
    """A rounded number for JSON; None where the grid has no value (NaN is not JSON)."""
    return round(float(v), digits) if np.isfinite(v) else None


def confirmed(f, overture_n):
    """Does data the model never saw agree with the find? (overture_n: PangeAI footprints it touches)"""
    if f["class"] == "building":
        return overture_n > 0
    if f["class"] == "liveable":
        return overture_n > 0 or f["ghsl"] > 0
    if f["class"] == "park":
        return f["ndvi"] >= 0.4 or f["tree_m"] >= 3
    return f["ndvi"] < 0.4   # a building site is bare: not green


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=2500)
    ap.add_argument("--device", default="metal")
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--source", choices=list(SOURCES), default="s2", help="s2: Sentinel-2 at 10 m; dop: aerial photos at 2 m (high-res)")
    a = ap.parse_args()
    global PIX_M, PATCH, SUFFIX, BLOCK, S
    PIX_M, PATCH, SUFFIX = SOURCES[a.source]
    S, BLOCK = 10 // PIX_M, 1000 // PIX_M
    t0 = time.time()

    imgs = {k: scene(k) for k in INPUTS}
    _, T10, CRS, date = imgs[INPUTS[0]]
    H10, W10 = imgs[INPUTS[0]][0].shape[1:]
    y10, roof10, n_buildings = labels((H10, W10), T10, CRS)
    if a.source == "s2":
        arr = np.concatenate([imgs[k][0] for k in INPUTS]).astype(np.float32) / 255
        T, y, roof = T10, y10, roof10
        source = f"Sentinel-2 L2A true colour at 10 m, {date} and {imgs[INPUTS[1]][3]} (PangeAI find_scenes)"
    else:
        with rasterio.open(HERE / f"cache/dop_{PIX_M}m.tif") as r:
            arr = r.read().astype(np.float32) / 255
            T = r.transform
        y, roof = fine_labels(y10, arr.shape[1:], T, CRS)
        source = f"aerial photos DOP20c (© GeoBasis-DE/LGB, dl-de/by-2-0) at {PIX_M} m, model/aerial.py"
    H, W = arr.shape[1:]
    hold = held_out_mask((H, W))
    sample = arr[:, ::7, ::7][:, ~hold[::7, ::7]]
    mean, std = sample.mean(1)[:, None, None], sample.std(1)[:, None, None] + 1e-6
    x = arr
    x -= mean
    x /= std
    del arr, sample
    freq = np.array([(y[~hold] == c).sum() for c in range(len(CLASSES))], np.float64)
    weights = (1 / np.sqrt(np.maximum(freq, 1) / freq.sum())).astype(np.float32)
    weights /= weights[freq > 0].mean()
    print(f"labels: {dict(zip(CLASSES, freq.astype(int).tolist()))}  ({time.time() - t0:.0f} s)")

    g, init = train_graph(x.shape[0], len(CLASSES))
    trainer = pyrlx.Trainer(g, wrt=list(init), init=init, device=a.device,
                            optimizer={"kind": "adamw", "lr": a.lr, "weight_decay": 1e-4},
                            schedule={"kind": "cosine", "total_steps": a.steps, "warmup_steps": 100}, clip_norm=1.0)
    losses = []
    def batch(step):
        return patches(x, y, hold, weights)
    def on_step(s, loss):
        losses.append(loss)
        if s % 100 == 0:
            print(f"  step {s:5d}  loss {np.mean(losses[-100:]):.4f}  ({time.time() - t0:.0f} s)", flush=True)
        return True
    trainer.run(a.steps, batch, on_step=on_step)
    params = trainer.params()
    trainer.save(str(HERE / f"rlx_unet{SUFFIX}.gguf"))

    sess = pyrlx.Session(a.device).compile(infer_graph(x.shape[0], len(CLASSES)))
    sess.set_params(params)
    pred, conf = predict(sess, x)
    print(f"predicted ({time.time() - t0:.0f} s)")

    test = hold & (y >= 0)
    per = {}
    for c, n in enumerate(CLASSES):
        tp = int(((pred == c) & (y == c) & test).sum())
        pp, ap_ = int(((pred == c) & test).sum()), int(((y == c) & test).sum())
        per[n] = {"precision": round(tp / pp, 3) if pp else None, "recall": round(tp / ap_, 3) if ap_ else None, "test_pixels": ap_}
    acc = float((pred[test] == y[test]).mean())

    # the city and its zones on the scene's grid
    bnd = json.loads((ROOT / "data/boundary/city.geojson").read_text())
    city = rasterize([transform_geom("EPSG:4326", CRS, f["geometry"]) for f in bnd.get("features", [bnd])], (H, W), transform=T, fill=0, default_value=1).astype(bool)
    zones, ctx = zones_on((H10, W10), T10, CRS)
    fs = finds(pred, conf, T, CRS, zones, ctx, roof, city)

    feats = json.loads((ROOT / "data/raw/features/buildings.geojson").read_text())["features"]
    tree = shapely.STRtree([shape(f["geometry"]) for f in feats if f.get("geometry")])
    rows = []
    for k, f in enumerate(sorted(fs, key=lambda f: (-f["confidence"], f["class"]))):
        n_ov = int(len(tree.query(f["geometry"], predicate="intersects")))
        rows.append({"type": "Feature", "id": f"find-{k + 1:04d}", "geometry": mapping(f["geometry"]), "properties": {
            "id": f"find-{k + 1:04d}", "class": f["class"], "confidence": f["confidence"], "area_ha": f["area_ha"],
            "zones": f["zones"], "h3_res10": hexes(f["geometry"]),
            "check_overture_buildings": n_ov, "check_ghsl_built_m2_per_ha": num(f["ghsl"], 1),
            "check_ndvi": num(f["ndvi"], 3), "check_tree_height_m": num(f["tree_m"], 1),
            "confirmed": confirmed(f, n_ov)}})
    (HERE / f"finds{SUFFIX}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": rows}))

    by_class = {n: sum(r["properties"]["class"] == n for r in rows) for n, _, _ in FIND_CLASSES}
    ok = sum(r["properties"]["confirmed"] for r in rows)
    sample = rng.choice(len(rows), size=min(10, len(rows)), replace=False) if rows else []
    report = {
        "model": f"rlx U-Net ({sum(v.size for v in params.values()):,} weights), {a.steps} steps on {a.device}",
        "source": source, "pixel_m": PIX_M,
        "scene": {"call_id": SCENES[INPUTS[0]], "date": date, "also": {k: SCENES[k] for k in INPUTS[1:]}},
        "labels": f"PangeAI building footprints (receipt {BUILDINGS_CALL}) and ESA WorldCover 2021 at 10 m in PangeAI land_cover (12 export_grid boxes, ece0443d8bdfb412 ... 1608e6ea18d25b2f)",
        "classes": CLASSES,
        "train_pixels": int(((~hold) & (y >= 0)).sum()),
        "held_out": {"pixels": int(test.sum()), "accuracy": round(acc, 3), "per_class": per},
        "finds": len(rows), "finds_by_class": by_class,
        "finds_by_zone": {z: sum(z in r["properties"]["zones"] for r in rows) for z in ("flood_river", "wildfire")},
        "finds_with_overture_building": sum(r["properties"]["check_overture_buildings"] > 0 for r in rows),
        "finds_with_ghsl_built": sum((r["properties"]["check_ghsl_built_m2_per_ha"] or 0) > 0 for r in rows),
        "finds_confirmed_by_either": ok,
        "precision_vs_independent_data": round(ok / len(rows), 3) if rows else None,
        "random_10": [{"id": rows[i]["id"], "class": rows[i]["properties"]["class"],
                       "overture_buildings": rows[i]["properties"]["check_overture_buildings"],
                       "ghsl_built_m2_per_ha": rows[i]["properties"]["check_ghsl_built_m2_per_ha"],
                       "confirmed": rows[i]["properties"]["confirmed"]} for i in sample],
        "rules": {"p_sure": P_SURE, "min_ha": 0.25, "min_ha_building": 0.1, "tile_m": TILE_M,
                  "near_homes_m": NEAR_HOMES_M, "h3_res": H3_RES, "roof_share": ROOF_SHARE, "patch_px": PATCH},
        "loss": {"first_100": round(float(np.mean(losses[:100])), 4), "last_100": round(float(np.mean(losses[-100:])), 4)},
        "receipts": {"scenes": [SCENES[k] for k in INPUTS], "buildings": BUILDINGS_CALL, "context": CONTEXT_CALL, "hazards": HAZARDS_CALL},
    }
    (HERE / f"report{SUFFIX}.json").write_text(json.dumps(report, indent=1))

    # a picture: the 2025 scene, each find in its class colour
    colours = {"building": (230, 57, 70), "liveable": (131, 56, 236), "building site": (255, 190, 11), "park": (6, 214, 160)}   # the twin's
    rgb = np.clip(imgs[INPUTS[0]][0].transpose(1, 2, 0).astype(np.float32) * 1.7, 0, 255)
    for f in fs:
        jj, ii = f["px"]
        rgb[jj, ii] = rgb[jj, ii] * 0.25 + np.array(colours[f["class"]]) * 0.75
    Image.fromarray(rgb.astype(np.uint8)).resize((W10 // 2, H10 // 2)).save(HERE / f"finds{SUFFIX}.jpg", quality=82)
    print(json.dumps({k: report[k] for k in ("model", "held_out", "finds", "finds_by_class", "finds_by_zone", "precision_vs_independent_data")}, indent=1))
    print(f"done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
