#!/bin/sh
# Re-records the shots that show the redesign (after a design rebuild). Run from pangeai-video/ with the twin on :8124.
set -e
export CHROME_PATH=${CHROME_PATH:-$(cd "$(dirname "$0")" && pwd)/chrome_gpu.sh}   # GPU on, see chrome_gpu.sh
for n in redesign green flood_again fire_again proof finale; do
  python3 "$HV" webrec . --name "$n" --url "http://localhost:8124/?film" --steps "rec/$n.steps.json" --realtime | grep -v '^Next'
done
