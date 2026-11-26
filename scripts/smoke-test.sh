#!/usr/bin/env bash
# Run the image the way Ocean Node does: uid 1000, no network, the wrapper
# mounted at /data/transformations/algorithm, inputs flat in /data/inputs.
#
# Usage: scripts/smoke-test.sh <image>
# Samples are from 歳旦発句牒 (NDL Digital Collections, pid 2534020, public
# domain), all saved without an extension, as a node may do:
#   inputs/0  page 3 as a single image
#   inputs/1  pages 3-4 as a ZIP built by scripts/iiif-to-zip.py
#   inputs/2  a ZIP with an entry pointing outside the archive (must be refused)
set -euo pipefail

IMAGE="${1:?usage: smoke-test.sh <image>}"
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/inputs" "$WORK/outputs" "$WORK/transformations"
chmod 777 "$WORK/outputs"

curl -fsSL -o "$WORK/inputs/0" "https://www.dl.ndl.go.jp/api/iiif/2534020/R0000003/full/1600,/0/default.jpg"
python3 "$HERE/iiif-to-zip.py" "https://dl.ndl.go.jp/api/iiif/2534020/manifest.json" "$WORK/inputs/1" --pages 3-4
python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1], "w").writestr("../escape.jpg", b"\xff\xd8\xff")' "$WORK/inputs/2"
cp "$HERE/../algorithm/c2d_entrypoint.py" "$WORK/transformations/algorithm"

docker run --rm --network none --user 1000:1000 \
  -v "$WORK/inputs:/data/inputs:ro" \
  -v "$WORK/transformations:/data/transformations:ro" \
  -v "$WORK/outputs:/data/outputs" \
  "$IMAGE" python data/transformations/algorithm

cat "$WORK/outputs/ocr-summary.json"
python3 "$HERE/check-smoke.py" "$WORK/outputs"
