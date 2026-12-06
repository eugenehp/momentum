#!/usr/bin/env python3
"""Assemble the static site from web/ into site/: the same output as `pipeline site`
(crates/pipeline/src/site.rs), with the standard library only, so hosts that build from the
repository without Rust (Vercel) can run it.   python3 build_site.py [--out DIR] [--cities a,b]

Binaries (.bin, .wasm, .glb) are published only as name.gz, which the browser unpacks
(web/dataurl.js); each city's index.json gets a content `version`, sw.js the build's hash and
index.html `window.__SITE`. A city's big binaries are also cut into pieces, name.p0.gz,
name.p1.gz, … (each gzipped on its own, about PART bytes packed), listed in index.json `parts`
as [bytes, where piece 1 starts, where piece 2 starts, …]: the browser fetches them side by
side and unpacks each straight into place as it streams in. Cities or layers marked `"publishable": false` are left out; a city
with such layers stops the build (use `pipeline site`, which can rewrite layers.bin).
"""
import argparse, gzip, hashlib, json, os, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
MARKER = ".site-build"
FILE_LIMIT = 100 << 20
PART = 256 << 10   # packed bytes per piece of a big binary; a binary under 2 pieces stays whole
MAX_PARTS = 8


def fnv(h, data):
    """FNV-1a, for content versions (cache busting, not security)."""
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def short(h):
    return f"{h & 0xFFFFFFFFFFFF:012x}"


def kind(p):
    ext = p.suffix[1:]
    if ext in ("br", "gz"):
        return None
    return "gzip" if ext in ("bin", "wasm", "glb") else "copy"


def pieces(raw, packed):
    """raw cut into up to MAX_PARTS ranges of about the same packed size (data compresses unevenly:
    equal raw ranges came out 60 KB to 580 KB), gzipped; returns (where pieces 1.. start, pieces)."""
    n = min(MAX_PARTS, -(-packed // PART))
    if n < 2:
        return [], []
    block = 64 << 10   # the packed size of each 64 KB block decides where the cuts go
    sizes = [len(gzip.compress(raw[i:i + block], 6, mtime=0)) for i in range(0, len(raw), block)]
    total, cuts, acc = sum(sizes), [], 0
    for b, size in enumerate(sizes[:-1]):
        acc += size
        if acc >= total * (len(cuts) + 1) / n:
            cuts.append((b + 1) * block)
    if not cuts:
        return [], []
    ends = [0] + cuts + [len(raw)]
    return cuts, [gzip.compress(raw[a:b], 9, mtime=0) for a, b in zip(ends, ends[1:])]


def mirror(src, dst, skip, split=False):
    """Copy (or gzip) every file of src into dst; returns ([(path, size)], content hash,
    {binary: [bytes, *starts]} for the binaries also published in pieces, with split)."""
    files = sorted(p for p in src.rglob("*") if p.is_file() and not skip(p.relative_to(src)) and kind(p))

    def one(f):
        rel = f.relative_to(src)
        if kind(f) == "copy":
            to, data = dst / rel, f.read_bytes()
        else:
            pre = f.with_name(f.name + ".gz")  # from `pipeline compress`, when up to date
            fresh = pre.exists() and pre.stat().st_mtime >= f.stat().st_mtime
            raw = f.read_bytes()
            data = pre.read_bytes() if fresh else gzip.compress(raw, 9, mtime=0)
            to = dst / f"{rel}.gz"
            cuts, parts = pieces(raw, len(data)) if split else ([], [])
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(data)
        out = [(to, len(data))]
        for k, part in enumerate(parts if kind(f) == "gzip" else []):
            (dst / f"{rel}.p{k}.gz").write_bytes(part)
            out.append((dst / f"{rel}.p{k}.gz", len(part)))
        listed = {rel.as_posix(): [len(raw)] + cuts} if kind(f) == "gzip" and parts else {}
        # hash a digest of the bytes: FNV over megabytes in Python is slow; any stable hash will do
        return out, listed, fnv(fnv(0xCBF29CE484222325, str(rel).encode()), hashlib.sha1(data).digest())

    with ThreadPoolExecutor(os.cpu_count() or 4) as ex:
        done = list(ex.map(one, files))
    h = 0xCBF29CE484222325
    for _, _, fh in done:
        h = fnv(h, fh.to_bytes(8, "little"))
    return [w for out, _, _ in done for w in out], h, {k: v for _, listed, _ in done for k, v in listed.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    ap.add_argument("--cities", type=lambda s: s.split(","))
    o = ap.parse_args()
    out = o.out.resolve()

    # start from an empty directory, but only ever delete one this step made
    if out.exists():
        if any(out.iterdir()) and not (out / MARKER).exists():
            sys.exit(f"{out} exists and was not made by build_site.py; pick another --out or remove it")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).write_text("made by `build_site.py`; deleted and rebuilt by it\n")
    (out / ".nojekyll").write_text("")

    # ---- cities ----
    rank = {c: i for i, c in enumerate(["sf", "bay", "nyc", "boston"])}
    ids = sorted((d.name for d in (WEB / "data").iterdir() if (d / "index.json").exists()),
                 key=lambda c: (rank.get(c, 99), c))
    if o.cities:
        missing = [c for c in o.cities if c not in ids]
        if missing:
            sys.exit(f"no built city {missing[0]!r} in web/data (have {', '.join(ids)})")
        ids = [c for c in ids if c in o.cities]

    written, cities = [], []
    for cid in ids:
        src, dst = WEB / "data" / cid, out / "data" / cid
        m = json.loads((src / "index.json").read_text())
        if m.get("publishable") is False:
            local = [s.get("name", "?") for s in m.get("sources", []) if s.get("publishable") is False]
            print(f"  {cid}: left out — sources for local use only: {'; '.join(local)}")
            continue
        lj = src / "layers.json"
        if lj.exists() and any(l.get("publishable") is False for l in json.loads(lj.read_text()).get("layers", [])):
            sys.exit(f"{cid}: has layers for local use only; build with `cargo run -p pipeline -- site` instead")
        files, h, parts = mirror(src, dst, lambda rel: rel == Path("index.json"), split=True)
        m["version"] = short(h)
        if parts:
            m["parts"] = parts
        data = json.dumps(m, separators=(",", ":")).encode()
        (dst / "index.json").write_bytes(data)
        files.append((dst / "index.json", len(data)))
        print(f"  {cid}: {len(files)} files, {sum(n for _, n in files) / 1048576:.1f} MB, version {short(h)}"
              + (f"; in pieces: {', '.join(f'{k} ({len(v)})' for k, v in sorted(parts.items()))}" if parts else ""))
        written += files
        cities.append({"id": cid, "name": m.get("short") or m.get("name") or cid, "count": m.get("count")})
    if not cities:
        sys.exit("no city to publish")

    # ---- the app ----
    def shell_skip(rel):
        return (rel.parts[0] in ("data", "tools", "shots", ".threers-build") or rel.name.startswith(".")
                or rel.name.endswith(".sh") or rel.name in ("index.html", "sw.js"))

    files, h, _ = mirror(WEB, out, shell_skip)
    written += files
    html = (WEB / "index.html").read_text()
    marker = "window.__SITE = null;"
    if marker not in html:
        sys.exit(f"web/index.html has no `{marker}` line to fill in")
    site = {"static": True, "gz": True, "cities": cities}
    html = html.replace(marker, f"window.__SITE = {json.dumps(site, separators=(',', ':'))};")
    h = fnv(h, html.encode())
    (out / "index.html").write_text(html)
    sw = (WEB / "sw.js").read_text().replace("__BUILD__", short(h))
    (out / "sw.js").write_text(sw)
    written += [(out / "index.html", len(html)), (out / "sw.js", len(sw))]

    # ---- limits ----
    total = sum(n for _, n in written)
    big, big_n = max(written, key=lambda f: f[1])
    print(f"site: {len(written)} files, {total / 1048576:.1f} MB in {out} "
          f"(largest {big.relative_to(out)} at {big_n / 1048576:.1f} MB), build {short(h)}")
    if big_n > FILE_LIMIT:
        sys.exit(f"{big} is {big_n / 1048576:.0f} MB: over the 100 MB file limit")


if __name__ == "__main__":
    main()
