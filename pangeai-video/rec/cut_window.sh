#!/bin/bash
# Like smooth_cut.sh, for a long recording (a whole film): cut [start, start + seconds] out first, then
# de-stutter and smooth only that, and clip it. Usage: rec/cut_window.sh <shot> <start> <seconds>
set -eo pipefail
n=$1; s=$2; d=$3
ffmpeg -v error -y -ss $(python3 -c "print(max(0, $s - 0.5))") -t $(python3 -c "print($d + 1)") -i "rec/$n.mp4" -an \
  -vf "scale=1920:1080:flags=lanczos,mpdecimate=hi=64*3:lo=64*2:frac=0.1:max=0,minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1" \
  -c:v libx264 -crf 14 -preset medium -pix_fmt yuv420p "rec/${n}_smooth.mp4"
python3 "$HV" clip . --src "rec/${n}_smooth.mp4" --name "$n" --ss 0.5 --to $(python3 -c "print(0.5 + $d)") </dev/null | grep 'clips/'
