#!/bin/sh
# Records every twin clip in realtime (the twin renders in workers, which the frame-by-frame recorder cannot slow).
# Needs the twin served on :8124 (./cli.sh). Run from pangeai-video/.
set -e
for n in flyin flood wildfire redesign green flood_again fire_again proof finale; do
  python3 "$HV" webrec . --name "$n" --url "http://localhost:8124/?film" --steps "rec/$n.steps.json" --realtime | grep -v '^Next'
done
