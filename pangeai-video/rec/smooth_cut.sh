#!/bin/bash
# De-stutter a realtime recording, then cut it like record_all.sh does.
# The realtime recorder repeats a frame when the browser misses one, and the next frame then jumps: drop the
# repeats (mpdecimate; its thresholds sit above the JPEG noise between two copies of a frame, else it keeps them all) and rebuild 60 fps with motion-compensated interpolation
# from the real timestamps, so the camera moves at an even rate. Usage: rec/smooth_cut.sh <shot> <seconds>
set -eo pipefail
n=$1; d=$2; LEAD=1.0
ffmpeg -v error -y -i "rec/$n.mp4" -an \
  -vf "scale=1920:1080:flags=lanczos,mpdecimate=hi=64*3:lo=64*2:frac=0.1:max=0,minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1" \
  -c:v libx264 -crf 14 -preset medium -pix_fmt yuv420p "rec/${n}_smooth.mp4"
python3 "$HV" clip . --src "rec/${n}_smooth.mp4" --name "$n" --ss $LEAD --to $(python3 -c "print($LEAD + $d)") </dev/null | grep 'clips/'
