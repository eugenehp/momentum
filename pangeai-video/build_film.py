#!/usr/bin/env python3
"""Builds the film with demoreel (hv.py build), with a shorter PangeAI intro and outro so the cut stays under the
brief's one minute: the same logo animations as demoreel's own, re-rendered at INTRO_D and OUTRO_D seconds into
pangeai-video/brand_short/ (demoreel's assets, with these two files replaced). demoreel itself is not changed.

    python3 pangeai-video/build_film.py [hv.py build options]      (DEMOREEL=/path/to/hv.py, or the installed plugin)
"""
import glob
import importlib.util
import os
import sys

INTRO_D, OUTRO_D = 2.5, 3.5     # demoreel: 3.0 and 5.0
HERE = os.path.dirname(os.path.abspath(__file__))
HV = os.environ.get("DEMOREEL") or sorted(glob.glob(os.path.expanduser(
    "~/.claude/plugins/cache/demoreel/demoreel/*/skills/demoreel/scripts/hv.py")))[-1]

spec = importlib.util.spec_from_file_location("hv", HV)
hv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hv)

# brand_short/: links to demoreel's assets, plus our own intro.mp4 and outro.mp4
short = os.path.join(HERE, "brand_short")
os.makedirs(short, exist_ok=True)
for f in os.listdir(hv.ASSETS):
    if f not in ("intro.mp4", "outro.mp4") and not os.path.exists(os.path.join(short, f)):
        os.symlink(os.path.join(hv.ASSETS, f), os.path.join(short, f))
hv.INTRO_D, hv.OUTRO_D = INTRO_D, OUTRO_D
for name, html in (("intro", hv.html_intro()), ("outro", hv.html_outro())):
    hv.render(html, os.path.join(HERE, "hf", "_" + name), os.path.join(short, name + ".mp4"))
hv.ASSETS = short

# video.json's "music_start": "auto" is resolved inside build; its last check reads it as a number again
sys.argv = [HV, "build", HERE] + sys.argv[1:]
try:
    hv.main()
except ValueError as e:
    if "auto" not in str(e):
        raise
