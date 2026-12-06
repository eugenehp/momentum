#!/usr/bin/env python3
"""The twin's pumps.json: the drainage pumping stations scripts/23_projects.py placed (data/projects/pumps.geojson),
cut down to what the overlay draws in the flood view of Redesign 2031. No calls.

    python3 -I scripts/twin_pumps.py [--twin-dir DIR]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    dest = Path(sys.argv[sys.argv.index("--twin-dir") + 1]) if "--twin-dir" in sys.argv else ROOT / "twin/web/data/potsdam"
    feats = json.loads((ROOT / "data/projects/pumps.geojson").read_text())["features"]
    stations = [{"id": f["id"], "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1],
                 "q_m3s": f["properties"]["q_m3s"], "kw": f["properties"]["kw"]} for f in feats]
    out = dest / "pumps.json"
    out.write_text(json.dumps({"generated_by": "scripts/twin_pumps.py from data/projects/pumps.geojson (scripts/23_projects.py)",
                               "stations": stations}, separators=(",", ":")))
    print(f"{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}: {len(stations)} stations")


if __name__ == "__main__":
    main()
