#!/usr/bin/env bash
# Record the viewer's guided walkthrough as an MP4, with a contact sheet and validation.json.
# Run from the repo root: uv run bm run tacoma-3505-e-g/viewer video     (WORKERS=n to change the parallel browsers)
# Needs Node, FFmpeg and Playwright's Chromium (installed below if this Playwright version has none).
# Writes build/tacoma-3505-e-g/viewer/ and copies the MP4, contact sheet and validation.json to the deliverables.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
deliv="projects/tacoma-3505-e-g/deliverables/viewer"
out="build/tacoma-3505-e-g/viewer"
mp4="tacoma-3505-e-g-walkthrough.mp4"
fps=24

(cd "$here" && npm ci --no-audit --no-fund >/dev/null)
exe="$(cd "$here" && node -e "console.log(require('playwright').chromium.executablePath())")"
[ -x "$exe" ] || (cd "$here" && npx playwright install chromium >/dev/null)

# the camera path must clear every wall, floor, stair and piece of furniture before anything is recorded
node "$here/route.cjs" "$deliv" 5
route="$(node "$here/route.cjs" "$deliv" 5 --json)"

rm -rf "$out/frames" && mkdir -p "$out/frames"
count="$(node "$here/walkthrough.cjs" "$deliv" "$out" --count --fps $fps)"
workers="${WORKERS:-$(nproc)}"; [ "$workers" -gt 4 ] && workers=4
per=$(( (count + workers - 1) / workers ))
echo "recording $count frames at $fps fps in $workers browsers"
pids=()
for ((w = 0; w < workers; w++)); do
  node "$here/walkthrough.cjs" "$deliv" "$out" --fps $fps --from $((w * per)) --to $(((w + 1) * per)) &
  pids+=($!)
done
for pid in "${pids[@]}"; do wait "$pid"; done
got="$(find "$out/frames" -name 'f*.png' | wc -l)"
[ "$got" -eq "$count" ] || { echo "captured $got of $count frames" >&2; exit 1; }

ffmpeg -v error -y -framerate $fps -i "$out/frames/f%05d.png" -c:v libx264 -preset slow -pix_fmt yuv420p -crf 21 \
  -movflags +faststart "$out/$mp4"
# 24 frames, one every ~5 s, as a 6 x 4 contact sheet for the README
ffmpeg -v error -y -i "$out/$mp4" -vf "select='not(mod(n\,$(( count / 24 ))))',scale=480:-1,tile=6x4" -frames:v 1 \
  -q:v 4 "$out/walkthrough-contact-sheet.jpg"

ffmpeg -v error -xerror -i "$out/$mp4" -f null -
decoded="$(ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of csv=p=0 "$out/$mp4")"
uv run --no-sync python - "$out/validation.json" "$count" "$decoded" "$fps" "$route" <<'PY'
import json, sys
path, count, decoded, fps, route = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), json.loads(sys.argv[5])
if decoded != count:
    sys.exit(f"decoded {decoded} frames, captured {count}")
v = {"video": "tacoma-3505-e-g-walkthrough.mp4", "frames": count, "fps": fps, "duration_s": round(count / fps, 3),
     "size": [1280, 720], "ffmpeg_full_decode": "passed", "decoded_frames": decoded, "route": route}
json.dump(v, open(path, "w"), indent=2)
print(f"video ok: {decoded} frames decoded")
PY
cp "$out/$mp4" "$out/walkthrough-contact-sheet.jpg" "$out/validation.json" "$deliv/"
echo "wrote $deliv/$mp4 (publish with: uv run bm publish tacoma-3505-e-g/viewer $deliv/$mp4)"
