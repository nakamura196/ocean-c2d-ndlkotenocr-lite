#!/usr/bin/env bash
# Run the image the way Ocean Node does: uid 1000, no network, the wrapper
# mounted at /data/transformations/algorithm, inputs flat in /data/inputs.
#
# Usage: scripts/smoke-test.sh <image>
# The sample is page 3 of 歳旦発句牒 (NDL Digital Collections, pid 2534020,
# public domain). It is saved without an extension, as a node may do.
set -euo pipefail

IMAGE="${1:?usage: smoke-test.sh <image>}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/inputs" "$WORK/outputs" "$WORK/transformations"
chmod 777 "$WORK/outputs"

curl -fsSL -o "$WORK/inputs/0" "https://www.dl.ndl.go.jp/api/iiif/2534020/R0000003/full/1600,/0/default.jpg"
cp "$(dirname "$0")/../algorithm/c2d_entrypoint.py" "$WORK/transformations/algorithm"

docker run --rm --network none --user 1000:1000 \
  -v "$WORK/inputs:/data/inputs:ro" \
  -v "$WORK/transformations:/data/transformations:ro" \
  -v "$WORK/outputs:/data/outputs" \
  "$IMAGE" python data/transformations/algorithm

cat "$WORK/outputs/ocr-summary.json"
python3 - "$WORK/outputs/ocr-summary.json" <<'PY'
import json, sys
s = json.load(open(sys.argv[1]))
assert s["succeeded"] == 1, "OCR failed"
assert s["totalCharacters"] > 20, "too little text recognised"
print("smoke test passed")
PY
