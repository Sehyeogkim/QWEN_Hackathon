#!/usr/bin/env bash
# Render Vla and Agentic loops to GIF + MP4. Run from this folder after `npm i`. Needs ffmpeg.
set -euo pipefail
cd "$(dirname "$0")"
for id in Vla Agentic; do
  name=$( [ "$id" = Vla ] && echo vla_loop || echo agentic_loop )
  rm -rf "seq_$id"
  npx remotion render src/index.tsx "$id" "seq_$id" --public-dir=. --sequence --image-format=png
  ffmpeg -y -framerate 20 -i "seq_$id/element-%03d.png" -filter_complex \
    "split[a][b];[a]palettegen=max_colors=256:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle" \
    -loop 0 "$name.gif"
  ffmpeg -y -framerate 20 -i "seq_$id/element-%03d.png" -c:v libx264 -crf 16 -pix_fmt yuv420p "$name.mp4"
  rm -rf "seq_$id"
done
