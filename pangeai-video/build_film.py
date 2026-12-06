#!/usr/bin/env python3
"""Builds the film with demoreel (hv.py build), with a shorter PangeAI intro and no PangeAI outro so the cut stays
near the brief's one minute: the intro is demoreel's logo animation re-rendered at INTRO_D seconds, and the outro is
OUTRO_D seconds of black, so the film ends on the team card (it fades out, the music fades over the last 2.5 s). Both
go into pangeai-video/brand_short/ (demoreel's assets, with these two files replaced). demoreel itself is not changed.

    python3 pangeai-video/build_film.py [hv.py build options]      (DEMOREEL=/path/to/hv.py, or the installed plugin)
"""
import glob
import importlib.util
import os
import sys

INTRO_D, OUTRO_D = 2.5, 0.4     # demoreel: 3.0 and 5.0 (its outro: the "Created with PangeAI" card)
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
hv.render(hv.html_intro(), os.path.join(HERE, "hf", "_intro"), os.path.join(short, "intro.mp4"))
# the outro: black, after the team card's fade to black
hv.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=%dx%d:r=%d:d=%s" % (hv.W, hv.H, hv.FPS, OUTRO_D),
        "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", os.path.join(short, "outro.mp4")])
hv.ASSETS = short

# video.json's "music_start": "auto" is resolved inside build; its last check reads it as a number again
sys.argv = [HV, "build", HERE] + sys.argv[1:]
try:
    hv.main()
except ValueError as e:
    if "auto" not in str(e):
        raise
