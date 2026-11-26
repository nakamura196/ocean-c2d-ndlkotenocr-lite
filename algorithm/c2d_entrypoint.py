"""
Ocean Compute-to-Data wrapper for NDL Koten OCR-Lite.

Reads every image under /data/inputs, runs the OCR on it, and writes the
results to /data/outputs. An input may be a single image or a ZIP of page
images (see "ZIP input" below).

How Ocean Node lays out a job (checked against its source):
  - Inputs are placed flat as /data/inputs/<name>, where <name> is the
    basename of the asset's file URL. The name may lack an extension or be
    misleading (NDL IIIF URLs all end in default.jpg), so this script
    detects images and ZIPs by their first bytes.
  - This script itself is placed at /data/transformations/algorithm and run
    as `python $ALGO`.
  - The job runs as uid 1000 with no network access.

ZIP input:
  - Page images (jpg, jpeg, png, tif, tiff, jp2, bmp) anywhere in the ZIP.
  - Pages are read in natural name order (0001.jpg, 0002.jpg, ... or
    1.jpg, 2.jpg, ..., 10.jpg). Zero-padded names are recommended.
  - Folders are allowed; outputs keep the same folders.
  - Other files, hidden files and __MACOSX/ are skipped.
  - Entries that would land outside the extraction folder are refused, and
    the archive is refused if it exceeds C2D_MAX_PAGES pages (default 200)
    or C2D_MAX_UNZIPPED_MB megabytes once extracted (default 4096).
  - scripts/iiif-to-zip.py builds such a ZIP from a IIIF manifest.

Outputs (one set per page; ZIP pages keep their folder inside the ZIP):
  <stem>.txt       plain text
  <stem>.xml       NDL layout XML
  <stem>_tei.xml   TEI
  <stem>.json      recognised lines with coordinates
  ocr-summary.json what was read, and how long it took (rewritten after
                   every page, so it survives a job that runs out of time)
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

INPUT_DIR = os.environ.get("C2D_INPUT_DIR", "/data/inputs")
OUTPUT_DIR = os.environ.get("C2D_OUTPUT_DIR", "/data/outputs")
OCR_DIR = os.environ.get("NDLKOTENOCR_HOME", "/ndlkotenocr/src")
MAX_PAGES = int(os.environ.get("C2D_MAX_PAGES", "200"))
MAX_UNZIPPED_BYTES = int(os.environ.get("C2D_MAX_UNZIPPED_MB", "4096")) * 1024 * 1024

# Extensions accepted by upstream src/ocr.py (it compares in lower case).
EXTS = ("jpg", "jpeg", "png", "tif", "tiff", "jp2", "bmp")

MAGIC = [
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"II*\x00", "tif"),
    (b"MM\x00*", "tif"),
    (b"\x00\x00\x00\x0cjP  ", "jp2"),
    (b"BM", "bmp"),
    (b"PK\x03\x04", "zip"),
]


def sniff(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError:
        return None
    for prefix, kind in MAGIC:
        if head.startswith(prefix):
            return kind
    return None


def natural_key(text):
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", text)]


def skipped(relpath):
    parts = relpath.replace("\\", "/").split("/")
    # "." and ".." are path steps, not hidden files: keep them so that an
    # entry such as "../x.jpg" reaches the outside-the-folder check.
    return any((p.startswith(".") and p not in (".", "..")) or p == "__MACOSX"
               for p in parts)


def extract_zip(path, dest):
    """Extract the page images of a ZIP into dest. Return the page count."""
    root = os.path.realpath(dest)
    with zipfile.ZipFile(path) as archive:
        members = [m for m in archive.infolist()
                   if not m.is_dir() and not skipped(m.filename)
                   and m.filename.rpartition(".")[2].lower() in EXTS]
        if len(members) > MAX_PAGES:
            raise ValueError(f"{len(members)} pages, more than C2D_MAX_PAGES={MAX_PAGES}")
        total = sum(m.file_size for m in members)
        if total > MAX_UNZIPPED_BYTES:
            raise ValueError(f"{total} bytes once extracted, more than C2D_MAX_UNZIPPED_MB")
        for member in members:
            target = os.path.realpath(os.path.join(root, member.filename))
            if not target.startswith(root + os.sep):
                raise ValueError(f"entry outside the archive folder: {member.filename}")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(member) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    return len(members)


def walk_sorted(root):
    for dirpath, dirs, files in os.walk(root):
        dirs.sort(key=natural_key)
        for name in sorted(files, key=natural_key):
            yield os.path.join(dirpath, name)


def collect_pages(input_dir, scratch):
    """Return a list of pages and a list of errors.

    Each page is a dict with "input" (what to report), "source" (file to
    read), "ext" (extension the OCR accepts) and "outdir" (output folder,
    relative to OUTPUT_DIR).
    """
    pages, errors = [], []
    archives = 0
    for path in walk_sorted(input_dir):
        rel = os.path.relpath(path, input_dir)
        if skipped(rel):
            continue
        kind = sniff(path)
        name_ext = rel.rpartition(".")[2].lower() if "." in os.path.basename(rel) else ""
        if kind == "zip":
            archives += 1
            dest = os.path.join(scratch, f"zip-{archives}")
            os.makedirs(dest)
            try:
                count = extract_zip(path, dest)
            except (ValueError, zipfile.BadZipFile) as exc:
                errors.append({"input": rel, "error": str(exc)})
                print(f"  {rel}: ZIP refused: {exc}")
                continue
            print(f"  {rel}: ZIP with {count} page images")
            for page in walk_sorted(dest):
                inner = os.path.relpath(page, dest)
                pages.append({
                    "input": f"{rel}!/{inner}",
                    "source": page,
                    "ext": inner.rpartition(".")[2].lower(),
                    "outdir": os.path.dirname(inner),
                    "stem": os.path.splitext(os.path.basename(inner))[0],
                })
        elif kind is not None or name_ext in EXTS:
            ext = name_ext if name_ext in EXTS else kind
            base = os.path.basename(rel)
            stem = os.path.splitext(base)[0] if name_ext in EXTS else base
            pages.append({"input": rel, "source": path, "ext": ext,
                          "outdir": "", "stem": stem or base})
    # A single image input whose name is meaningless (e.g. "0" or
    # "default.jpg") and pages from several archives can share a stem;
    # give duplicates a numeric suffix so outputs do not overwrite each other.
    used = set()
    for page in pages:
        unique, n = page["stem"], 1
        while (page["outdir"], unique) in used:
            n += 1
            unique = f"{page['stem']}-{n}"
        used.add((page["outdir"], unique))
        page["stem"] = unique
    return pages, errors


def count_text(txt_path):
    if not os.path.exists(txt_path):
        return 0, 0
    with open(txt_path, encoding="utf-8") as fh:
        body = fh.read()
    lines = len([x for x in body.splitlines() if x.strip()])
    return lines, len(body.replace("\n", ""))


def write_summary(pages, results, errors, finished):
    summary = {
        "engine": "NDL Koten OCR-Lite",
        "engineUrl": "https://github.com/ndl-lab/ndlkotenocr-lite",
        "engineCommit": os.environ.get("NDLKOTENOCR_COMMIT", "unknown"),
        "engineLicense": "CC BY 4.0",
        "finished": finished,
        "images": len(pages),
        "processed": len(results),
        "succeeded": sum(1 for r in results if r["ok"]),
        "totalLines": sum(r["lines"] for r in results),
        "totalCharacters": sum(r["characters"] for r in results),
        "refusedInputs": errors,
        "perFile": results,
    }
    tmp = os.path.join(OUTPUT_DIR, ".ocr-summary.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, os.path.join(OUTPUT_DIR, "ocr-summary.json"))
    return summary


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix="ocr-inputs-")
    print(f"Input directory: {INPUT_DIR}")
    pages, errors = collect_pages(INPUT_DIR, scratch)
    print(f"Images found: {len(pages)}")
    if not pages:
        print("No images found. Files present in the input directory:")
        for path in list(walk_sorted(INPUT_DIR))[:20]:
            print(f"  - {os.path.relpath(path, INPUT_DIR)}")

    results = []
    write_summary(pages, results, errors, finished=False)
    for index, page in enumerate(pages, 1):
        # The OCR names its outputs after the input file, so hand it a
        # symlink with the wanted stem and an extension it accepts.
        link_dir = os.path.join(scratch, "links", str(index))
        os.makedirs(link_dir)
        link = os.path.join(link_dir, f"{page['stem']}.{page['ext']}")
        os.symlink(os.path.abspath(page["source"]), link)
        out_dir = os.path.join(OUTPUT_DIR, page["outdir"])
        os.makedirs(out_dir, exist_ok=True)

        started = time.time()
        proc = subprocess.run(
            [sys.executable, "ocr.py", "--sourceimg", link, "--output", out_dir],
            cwd=OCR_DIR,
            capture_output=True,
            text=True,
        )
        seconds = round(time.time() - started, 1)
        txt = os.path.join(out_dir, f"{page['stem']}.txt")
        lines, chars = count_text(txt)
        ok = proc.returncode == 0 and os.path.exists(txt)
        output = os.path.join(page["outdir"], page["stem"])
        print(f"  [{index}/{len(pages)}] {page['input']}: {'ok' if ok else 'FAILED'} / "
              f"{lines} lines / {chars} characters / {seconds} s")
        if not ok and proc.stderr:
            print(proc.stderr[-800:])
        results.append({
            "input": page["input"],
            "output": output,
            "ok": ok,
            "lines": lines,
            "characters": chars,
            "seconds": seconds,
        })
        write_summary(pages, results, errors, finished=False)

    summary = write_summary(pages, results, errors, finished=True)
    shutil.rmtree(scratch, ignore_errors=True)
    print(f"\nTotal: {summary['succeeded']}/{len(pages)} images, "
          f"{summary['totalLines']} lines, {summary['totalCharacters']} characters")


if __name__ == "__main__":
    main()
