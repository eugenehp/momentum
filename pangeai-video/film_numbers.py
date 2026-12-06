"""Numbers the film shows that are not read straight off a PangeAI reply or a report: how the rlx model's finds
line up with the redesign.

Inputs: model/finds.geojson (the rlx model's finds, model/train_rlx.py; scene receipt 6c597a14529ecf56) and
data/projects/design_v2_green.geojson (the land the 2031 plan clears and gives back as wetland and forest; plan
shapes_ref 9580d5520d8e91c5). A find counts as on cleared land when its representative point lies in that land.

    /tmp/simcity-venv/bin/python -I pangeai-video/film_numbers.py     (needs shapely)
Writes pangeai-video/film_numbers.json.
"""
import collections
import json
from pathlib import Path

from shapely.geometry import shape
from shapely.ops import unary_union
from shapely.prepared import prep

ROOT = Path(__file__).resolve().parents[1]
green = json.load(open(ROOT / "data/projects/design_v2_green.geojson"))["features"]
cleared = prep(unary_union([shape(f["geometry"]) for f in green]))
finds = json.load(open(ROOT / "model/finds.geojson"))["features"]

total, on_cleared = collections.Counter(), collections.Counter()
for f in finds:
    c = f["properties"]["class"]
    total[c] += 1
    if cleared.intersects(shape(f["geometry"]).representative_point()):
        on_cleared[c] += 1

out = {
    "inputs": {"finds": "model/finds.geojson", "cleared_land": "data/projects/design_v2_green.geojson",
               "scene": "6c597a14529ecf56", "plan": "9580d5520d8e91c5"},
    "rule": "a find is on cleared land when its representative point lies in the plan's wetland or forest given back",
    "finds": sum(total.values()),
    "finds_on_cleared_land": sum(on_cleared.values()),
    "by_class": {c: {"finds": total[c], "on_cleared_land": on_cleared[c]} for c in total},
}
json.dump(out, open(Path(__file__).with_name("film_numbers.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
