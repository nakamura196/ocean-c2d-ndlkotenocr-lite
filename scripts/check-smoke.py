"""Check the outputs of scripts/smoke-test.sh. Usage: check-smoke.py <outputs dir>"""

import json
import os
import sys

out = sys.argv[1]
with open(os.path.join(out, "ocr-summary.json"), encoding="utf-8") as fh:
    s = json.load(fh)

assert s["finished"], "summary not marked finished"
assert s["images"] == 3 and s["succeeded"] == 3, "OCR failed"
inputs = [r["input"] for r in s["perFile"]]
assert inputs == ["0", "1!/0003.jpg", "1!/0004.jpg"], inputs
assert len(s["refusedInputs"]) == 1, "unsafe ZIP was not refused"
assert os.path.exists(os.path.join(out, "0003.txt")), "ZIP page output missing"
assert not os.path.exists(os.path.join(out, "..", "escape.jpg")), "ZIP escaped"
assert s["perFile"][0]["characters"] > 20, "too little text recognised"
print("smoke test passed")
