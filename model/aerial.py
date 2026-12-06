#!/usr/bin/env python3
"""The high-res input for the bonus model: the LGB's aerial photos (DOP20c, 20 cm true colour,
© GeoBasis-DE/LGB, dl-de/by-2-0) on the Sentinel-2 scenes' grid at 2 m, from the public WMS.

    /tmp/simcity-venv/bin/python -I model/aerial.py [--m 2]

Writes model/cache/dop_<m>m.tif (git-ignored: ~10,800 x 11,300 px, rebuilt from the WMS in a few
minutes), on the same box and UTM zone as data/raw/scenes/ (EPSG:25832, which is EPSG:32632 to the
centimetre), so 5 x 5 pixels at 2 m make one Sentinel-2 pixel.
"""
import argparse
import io
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import Affine

ROOT = Path(__file__).resolve().parents[1]
WMS = "https://isk.geobasis-bb.de/mapproxy/dop20c/service/wms"
LAYER = "bebb_dop20c"
TILE = 2000
UA = "simcity-potsdam bonus model (TUM.ai hackathon)"


def grid():
    """The scenes' box: (transform at 10 m, height, width)."""
    key = next(iter(json.loads((ROOT / "model/scenes.json").read_text())))
    f = sorted((ROOT / "data/raw/scenes").glob(f"{key}_*.tif"))[0]
    with rasterio.open(f) as r:
        return r.transform, r.height, r.width


def get(url, tries=5):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read()
            if body[:2] == b"\xff\xd8":
                return body
            raise RuntimeError(body[:200])
        except Exception as e:
            if k == tries - 1:
                raise
            print(f"    retry ({e})")
            time.sleep(3 * (k + 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--m", type=float, default=2.0, help="metres a pixel")
    a = ap.parse_args()
    t10, h10, w10 = grid()
    scale = 10 / a.m
    H, W = round(h10 * scale), round(w10 * scale)
    x0, y0 = t10.c, t10.f
    out = ROOT / f"model/cache/dop_{a.m:g}m.tif"
    out.parent.mkdir(parents=True, exist_ok=True)
    prof = dict(driver="GTiff", width=W, height=H, count=3, dtype="uint8", crs="EPSG:32632",
                transform=Affine(a.m, 0, x0, 0, -a.m, y0), tiled=True, blockxsize=512, blockysize=512,
                compress="jpeg", jpeg_quality=88, photometric="YCBCR")
    n = ((H + TILE - 1) // TILE) * ((W + TILE - 1) // TILE)
    print(f"==> DOP20c at {a.m:g} m: {W} x {H} px in {n} WMS tiles -> {out.relative_to(ROOT)}")
    with rasterio.open(out, "w", **prof) as dst:
        k = 0
        for j in range(0, H, TILE):
            for i in range(0, W, TILE):
                h, w = min(TILE, H - j), min(TILE, W - i)
                minx, maxy = x0 + i * a.m, y0 - j * a.m
                maxx, miny = minx + w * a.m, maxy - h * a.m
                url = (f"{WMS}?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS={LAYER}&STYLES=&CRS=EPSG:25832"
                       f"&BBOX={minx},{miny},{maxx},{maxy}&WIDTH={w}&HEIGHT={h}&FORMAT=image/jpeg")
                img = np.asarray(Image.open(io.BytesIO(get(url))).convert("RGB"))
                dst.write(img.transpose(2, 0, 1), window=rasterio.windows.Window(i, j, w, h))
                k += 1
                print(f"  {k}/{n}", flush=True)
    print(f"==> {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
