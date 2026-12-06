#!/usr/bin/env python3
"""Pull a Sentinel-2 scene over Potsdam through PangeAI's find_scenes, keep it, and list it for the twin.

    ./cli.sh sentinel                        summer (May-September) of this year
    ./cli.sh sentinel --year 2023            summer 2023
    ./cli.sh sentinel --start 2024-03-01 --end 2024-04-30 [--point 13.06 52.4] [--key s2_spring24]
    ./cli.sh sentinel --list                 the scenes pulled so far

find_scenes goes through scripts/pangeai.py, so the call and its receipt land in log/calls.jsonl and
pangeai_ids.txt. A period already asked for is not asked again (its logged reply is reused).
The scene, clipped to the city's box, is saved as data/raw/scenes/<key>_<date>.tif (10 m true colour,
in the scene's own UTM zone) and listed in model/scenes.json as key -> call_id. model/twin_layers.py
then cuts it to the terrain tiles as a basemap ("Sentinel-2 <year>"); pass --no-layers to skip that.
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import rasterio
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds

ROOT = Path(__file__).resolve().parents[1]
SCENES = ROOT / "model/scenes.json"
OUT = ROOT / "data/raw/scenes"
POINT = [13.06, 52.4]   # central Potsdam, as the first scene was asked for
PAD = 0.01              # degrees around the boundary box


def city_bounds():
    xs, ys = [], []
    def walk(c):
        if isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        else:
            for x in c:
                walk(x)
    b = json.loads((ROOT / "data/boundary/city.geojson").read_text())
    for f in b.get("features", [b]):
        walk(f["geometry"]["coordinates"])
    return min(xs), min(ys), max(xs), max(ys)


def logged(args):
    """call_id of a logged find_scenes with exactly these arguments, if any."""
    for line in open(ROOT / "log/calls.jsonl"):
        e = json.loads(line)
        if e["tool"] == "find_scenes" and e["args"] == args and (ROOT / e.get("raw", "")).is_file():
            return e["call_id"]
    return None


def find(args, note):
    cid = logged(args)
    if cid:
        print(f"==> find_scenes {json.dumps(args)}: already logged, receipt {cid}")
        return cid
    print(f"==> find_scenes {json.dumps(args)}")
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/pangeai.py"), "call", "find_scenes",
                        "--args", json.dumps(args), "--note", note], capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or [""])[-1]
    try:
        return json.loads(last)["call_id"]
    except (ValueError, KeyError):
        sys.exit(f"find_scenes failed: {(r.stderr or r.stdout).strip()[-600:]}")


def save(key, cid):
    s = json.loads((ROOT / f"log/raw/{cid}.json").read_text())["reply"]["payload"]["scene"]
    path = OUT / f"{key}_{s['date']}.tif"
    if not path.exists():
        OUT.mkdir(parents=True, exist_ok=True)
        print(f"==> clipping {s['href']}")
        with rasterio.open("/vsicurl/" + s["href"]) as src:
            w, s_, e, n = city_bounds()   # with ~700 m to spare: the terrain reaches past the boundary
            b = transform_bounds("EPSG:4326", src.crs, w - PAD, s_ - PAD, e + PAD, n + PAD, densify_pts=21)
            win = from_bounds(*b, transform=src.transform).round_offsets().round_lengths()
            arr = src.read([1, 2, 3], window=win, boundless=True, fill_value=0)
            prof = dict(driver="GTiff", width=arr.shape[2], height=arr.shape[1], count=3, dtype="uint8",
                        crs=src.crs, transform=src.window_transform(win), compress="deflate", predictor=2,
                        tiled=True, photometric="RGB")
        with rasterio.open(path, "w", **prof) as dst:
            dst.write(arr)
            dst.update_tags(pangeai_call_id=cid, date=s["date"], source=s["href"])
    print(f"==> {path.relative_to(ROOT)}  ({s['date']}, receipt {cid}, {path.stat().st_size / 1e6:.1f} MB)")
    return s["date"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--year", type=int, help="summer (May-September) of this year")
    ap.add_argument("--start", help="first day, YYYY-MM-DD")
    ap.add_argument("--end", help="last day, YYYY-MM-DD")
    ap.add_argument("--point", nargs=2, type=float, metavar=("LON", "LAT"), default=POINT)
    ap.add_argument("--key", help="name in model/scenes.json (default s2_<year>)")
    ap.add_argument("--note", help="why, for the call log")
    ap.add_argument("--no-layers", action="store_true", help="don't rebuild the twin's layers")
    ap.add_argument("--list", action="store_true", help="list the scenes pulled so far")
    a = ap.parse_args()

    scenes = json.loads(SCENES.read_text()) if SCENES.exists() else {}
    if a.list:
        for k, cid in scenes.items():
            s = json.loads((ROOT / f"log/raw/{cid}.json").read_text())["reply"]["payload"]["scene"]
            print(f"  {k:14} {s['date']}  receipt {cid}")
        return
    if a.start or a.end:
        if not (a.start and a.end):
            ap.error("--start and --end go together")
        start, end = a.start, a.end
    else:
        y = a.year or dt.date.today().year
        start, end = f"{y}-05-01", f"{y}-09-30"
    key = a.key or f"s2_{start[:4]}"
    args = {"point": [round(v, 6) for v in a.point], "start": start, "end": end}
    cid = find(args, a.note or f"least cloudy Sentinel-2 scene over Potsdam, {start} to {end} ({key})")
    save(key, cid)
    if scenes.get(key) not in (None, cid):
        print(f"    {key} was receipt {scenes[key]}; now {cid}")
    scenes[key] = cid
    SCENES.write_text(json.dumps(scenes, indent=1) + "\n")
    if not a.no_layers:
        subprocess.run([sys.executable, "-I", str(ROOT / "model/twin_layers.py")], check=True)


if __name__ == "__main__":
    main()
