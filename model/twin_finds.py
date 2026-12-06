#!/usr/bin/env python3
"""The bonus model's finds for the twin's model panel (web/model-finds.js): shapes to draw and click,
and what each find claims, with the model's scorecard.

    /tmp/simcity-venv/bin/python -I model/twin_finds.py      (run by model/twin_layers.py too)

Reads model/finds.geojson and model/report.json; writes twin/web/data/potsdam/model/:

finds.bin, little-endian, after the magic "FND1" and u32 n (finds), two sections (the filled shape,
then a 6 m outline), each:
    u32 nV, u32 nI, u32 vStart[n+1], u32 iStart[n+1], f32 xz[2 nV] (city frame, m), u32 idx[nI]
    find k's vertices are vStart[k] .. vStart[k+1]; its triangles idx[iStart[k] .. iStart[k+1]],
    counted from vStart[k].
finds.json: { meta: the scorecard and receipts, finds: [{ id, x, z, r, conf, area, cls, zones, ov, ghsl, ndvi,
tree, ok, hex }] } (ok: independent data confirms it; hex: the H3 resolution-10 cells it covers)
in the order of finds.bin; x, z the centre and r the radius (m) the camera frames.
"""
import json
import struct
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "twin/web/data/potsdam"
OUT = WEB / "model"
SIMPLIFY = 0.4        # of the model's pixel size: finds are pixel outlines, under half a pixel off is invisible
OUTLINE_M = 6.0        # outline width, drawn on the selected find
SCENE_CALL = "6c597a14529ecf56"
HAZARDS_CALL = "3006536abf963ada"


def triangles(poly):
    """Vertices (n x 2) and triangles (m x 3) of a polygon (holes kept)."""
    verts, index, tris = [], {}, []
    for t in shapely.constrained_delaunay_triangles(poly).geoms:
        tri = []
        for p in list(t.exterior.coords)[:3]:
            key = (round(p[0], 2), round(p[1], 2))
            if key not in index:
                index[key] = len(verts)
                verts.append(key)
            tri.append(index[key])
        tris.append(tri)
    return np.array(verts, np.float32).reshape(-1, 2), np.array(tris, np.uint32).reshape(-1, 3)


def section(geoms):
    vs, is_, xz, idx = [0], [0], [], []
    for g in geoms:
        v, t = [], []
        for part in getattr(g, "geoms", [g]):
            if part.is_empty or part.area < 1:
                continue
            pv, pt = triangles(part)
            t.append(pt + sum(len(a) for a in v))
            v.append(pv)
        v = np.concatenate(v) if v else np.zeros((0, 2), np.float32)
        t = np.concatenate(t) if t else np.zeros((0, 3), np.uint32)
        xz.append(v)
        idx.append(t.ravel())
        vs.append(vs[-1] + len(v))
        is_.append(is_[-1] + t.size)
    xz, idx = np.concatenate(xz), np.concatenate(idx).astype(np.uint32)
    return (struct.pack("<II", len(xz), len(idx)) + np.array(vs, "<u4").tobytes() + np.array(is_, "<u4").tobytes()
            + xz.astype("<f4").tobytes() + idx.astype("<u4").tobytes())


def main(suffix=""):
    """One model's finds: suffix "" (Sentinel-2, 10 m) or "_hr" (aerial photos, 2 m)."""
    if not (ROOT / f"model/finds{suffix}.geojson").exists():
        return
    wms = json.loads((WEB / "basemap.json").read_text())["imagery"]["wms"]
    to_xz = lambda c: np.column_stack([(c[:, 0] - wms["lon0"]) / wms["lonPerM"], (wms["lat0"] - c[:, 1]) / wms["latPerM"]])
    fc = json.loads((ROOT / f"model/finds{suffix}.geojson").read_text())["features"]
    report = json.loads((ROOT / f"model/report{suffix}.json").read_text())
    shapes, outlines, rows = [], [], []
    for i, f in enumerate(fc):
        tol = SIMPLIFY * report.get("pixel_m", 10)
        if f["properties"]["class"] != "building":
            tol = max(tol, 3.0)   # parks and yards need no 2 m steps; roofs keep them
        g = shapely.make_valid(shapely.transform(shape(f["geometry"]), to_xz).simplify(tol))
        if g.is_empty:
            continue
        p = f["properties"]
        c = g.centroid
        x0, z0, x1, z1 = g.bounds
        shapes.append(g)
        outlines.append(g.boundary.buffer(OUTLINE_M / 2, quad_segs=1, join_style="mitre"))
        rows.append({"id": p.get("id") or f.get("id") or f"find-{i:04d}", "x": round(c.x, 1), "z": round(c.y, 1),
                     "r": round(max(x1 - x0, z1 - z0) / 2, 1), "conf": p["confidence"], "area": p["area_ha"],
                     "cls": p["class"], "zones": p["zones"], "ov": p.get("check_overture_buildings", 0),
                     "ghsl": p.get("check_ghsl_built_m2_per_ha", 0), "ndvi": p.get("check_ndvi"), "tree": p.get("check_tree_height_m"),
                     "ok": p.get("confirmed", p.get("check_overture_buildings", 0) > 0 or p.get("check_ghsl_built_m2_per_ha", 0) > 0),
                     "hex": p.get("h3_res10", [])})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"finds{suffix}.bin").write_bytes(b"FND1" + struct.pack("<I", len(rows)) + section(shapes) + section(outlines))
    held = report.get("held_out", {})
    meta = {
        "scene": report.get("scene", {}), "receipts": {"scene": SCENE_CALL, "hazards": HAZARDS_CALL, **report.get("receipts", {})},
        "model": report.get("model", "random forest"), "source": report.get("source"), "pixel_m": report.get("pixel_m", 10), "classes": report.get("classes"), "finds_by_class": report.get("finds_by_class"),
        "labels": report.get("labels"), "rules": report.get("rules"), "finds": len(rows),
        "finds_by_zone": report.get("finds_by_zone"), "held_out": held,
        "confirmed": {"overture": report.get("finds_with_overture_building"), "either": report.get("finds_confirmed_by_either")},
        "judge_sample": [r["id"] for r in report.get("random_10", [])],
    }
    (OUT / f"finds{suffix}.json").write_text(json.dumps({"meta": meta, "finds": rows}, separators=(",", ":")))
    b, j = OUT / f"finds{suffix}.bin", OUT / f"finds{suffix}.json"
    print(f"  finds{suffix}: {len(rows)} -> {b.relative_to(ROOT)} ({b.stat().st_size / 1e6:.1f} MB), {j.name} ({j.stat().st_size / 1e3:.0f} kB)")


if __name__ == "__main__":
    main()
    main("_hr")
