#!/bin/bash
# Records every twin shot in realtime (the twin renders in workers, which the frame-by-frame recorder cannot slow),
# then smooths each to an even 60 fps and cuts it to [LEAD, LEAD + its length] (smooth_cut.sh). Needs the twin on :8124. Run from pangeai-video/ with HV set to hv.py.
set -eo pipefail
# headless Chrome with the GPU on: without it the twin paints ~4 frames a second and the shots stutter
export CHROME_PATH=${CHROME_PATH:-$(cd "$(dirname "$0")" && pwd)/chrome_gpu.sh}
LEAD=1.0
ALL="flyin:4 flood:5.5 wildfire:4.5 model:4 model_plan:4 redesign:5.5 green:3 flood_again:5 fire_again:4.5 finale:4.5"
# optional arguments: only these shots (names), e.g. ./rec/record_all.sh flood wildfire
for spec in $ALL; do
  n=${spec%%:*}
  if [ $# -gt 0 ]; then case " $* " in *" $n "*) ;; *) continue;; esac; fi
  d=${spec#*:}; q=""
  case $n in model*) q="&finds";; esac
  # one retry: a page that loads while the twin's files are being swapped can time out
  python3 "$HV" webrec . --name "$n" --url "http://localhost:8124/?film$q" --steps "rec/$n.steps.json" --realtime </dev/null | grep -v '^Next' \
    || python3 "$HV" webrec . --name "$n" --url "http://localhost:8124/?film$q" --steps "rec/$n.steps.json" --realtime </dev/null | grep -v '^Next' \
    || { echo "FAILED: $n"; exit 1; }
  "$(dirname "$0")/smooth_cut.sh" "$n" "$d"     # drops the repeated frames, interpolates to an even 60 fps, cuts
done
