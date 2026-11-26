"""
Ocean Compute-to-Data wrapper for NDL Koten OCR-Lite.

Reads every image under /data/inputs, runs the OCR on it, and writes the
results to /data/outputs.

How Ocean Node lays out a job (checked against its source):
  - Inputs are placed flat as /data/inputs/<name>, where <name> is the
    basename of the asset's file URL. The name may lack an extension, so
    this script also detects images by their first bytes.
  - This script itself is placed at /data/transformations/algorithm and run
    as `python $ALGO`.
  - The job runs as uid 1000 with no network access.

Outputs (one set per image):
  <stem>.txt       plain text
  <stem>.xml       NDL layout XML
  <stem>_tei.xml   TEI
  <stem>.json      recognised lines with coordinates
  ocr-summary.json what was read, and how long it took
"""

import json
import os
import subprocess
import sys
import tempfile
import time

INPUT_DIR = os.environ.get("C2D_INPUT_DIR", "/data/inputs")
OUTPUT_DIR = os.environ.get("C2D_OUTPUT_DIR", "/data/outputs")
OCR_DIR = os.environ.get("NDLKOTENOCR_HOME", "/ndlkotenocr/src")

# Extensions accepted by upstream src/ocr.py (it compares in lower case).
EXTS = ("jpg", "jpeg", "png", "tif", "tiff", "jp2", "bmp")

MAGIC = [
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"II*\x00", "tif"),
    (b"MM\x00*", "tif"),
    (b"\x00\x00\x00\x0cjP  ", "jp2"),
    (b"BM", "bmp"),
]


def sniff(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError:
        return None
    for prefix, ext in MAGIC:
        if head.startswith(prefix):
            return ext
    return None


def collect_images(root, workdir):
    """Return (original name, path to pass to the OCR) for each image.

    Files whose name lacks a usable extension are symlinked into workdir
    under a name the OCR accepts. Duplicate stems get a numeric suffix so
    that outputs do not overwrite each other.
    """
    found = []
    used = set()
    for dirpath, _dirs, files in os.walk(root):
        for name in sorted(files):
            path = os.path.join(dirpath, name)
            stem, dot, ext = name.rpartition(".")
            ext = ext.lower() if dot else ""
            if ext not in EXTS:
                ext = sniff(path)
                if ext is None:
                    continue
                stem = name
            elif not stem:
                stem = name
            unique = stem
            n = 1
            while unique in used:
                n += 1
                unique = f"{stem}-{n}"
            used.add(unique)
            target = os.path.join(workdir, f"{unique}.{ext}")
            os.symlink(os.path.abspath(path), target)
            found.append((os.path.relpath(path, root), target))
    return found


def count_text(txt_path):
    if not os.path.exists(txt_path):
        return 0, 0
    with open(txt_path, encoding="utf-8") as fh:
        body = fh.read()
    lines = len([x for x in body.splitlines() if x.strip()])
    return lines, len(body.replace("\n", ""))


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    workdir = tempfile.mkdtemp(prefix="ocr-inputs-")
    images = collect_images(INPUT_DIR, workdir)

    print(f"Input directory: {INPUT_DIR}")
    print(f"Images found: {len(images)}")
    if not images:
        print("No images found. Files present in the input directory:")
        for dirpath, _dirs, files in os.walk(INPUT_DIR):
            for name in files[:20]:
                print(f"  - {os.path.relpath(os.path.join(dirpath, name), INPUT_DIR)}")

    results = []
    for original, path in images:
        started = time.time()
        proc = subprocess.run(
            [sys.executable, "ocr.py", "--sourceimg", path, "--output", OUTPUT_DIR],
            cwd=OCR_DIR,
            capture_output=True,
            text=True,
        )
        seconds = round(time.time() - started, 1)
        stem = os.path.splitext(os.path.basename(path))[0]
        lines, chars = count_text(os.path.join(OUTPUT_DIR, f"{stem}.txt"))
        ok = proc.returncode == 0 and os.path.exists(os.path.join(OUTPUT_DIR, f"{stem}.txt"))
        print(f"  {original}: {'ok' if ok else 'FAILED'} / {lines} lines / "
              f"{chars} characters / {seconds} s")
        if not ok and proc.stderr:
            print(proc.stderr[-800:])
        results.append({
            "input": original,
            "output": stem,
            "ok": ok,
            "lines": lines,
            "characters": chars,
            "seconds": seconds,
        })

    summary = {
        "engine": "NDL Koten OCR-Lite",
        "engineUrl": "https://github.com/ndl-lab/ndlkotenocr-lite",
        "engineCommit": os.environ.get("NDLKOTENOCR_COMMIT", "unknown"),
        "engineLicense": "CC BY 4.0",
        "images": len(images),
        "succeeded": sum(1 for r in results if r["ok"]),
        "totalLines": sum(r["lines"] for r in results),
        "totalCharacters": sum(r["characters"] for r in results),
        "perFile": results,
    }
    with open(os.path.join(OUTPUT_DIR, "ocr-summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)

    print(f"\nTotal: {summary['succeeded']}/{len(images)} images, "
          f"{summary['totalLines']} lines, {summary['totalCharacters']} characters")


if __name__ == "__main__":
    main()
