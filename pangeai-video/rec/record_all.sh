#!/bin/bash
# Records every twin shot in realtime (the twin renders in workers, which the frame-by-frame recorder cannot slow),
# then cuts each to [LEAD, LEAD + its length]. Needs the twin on :8124. Run from pangeai-video/ with HV set to hv.py.
set -eo pipefail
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
  python3 "$HV" clip . --src "rec/$n.mp4" --name "$n" --ss $LEAD --to $(python3 -c "print($LEAD + $d)") </dev/null | grep 'clips/'
done
