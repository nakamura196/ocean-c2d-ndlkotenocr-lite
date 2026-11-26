#!/usr/bin/env python3
"""
Build a page-image ZIP for this algorithm from a IIIF manifest.

The C2D job has no network access, so the images must be fetched before
publishing. This script downloads each canvas image through the IIIF Image
API at a given width and stores it as 0001.jpg, 0002.jpg, ... in canvas
order, which is the layout the algorithm expects.

Usage:
  scripts/iiif-to-zip.py <manifest URL> <out.zip> [--width 1600] [--pages 1-7]

Works with IIIF Presentation API 2 and 3, standard library only.
"""

import argparse
import json
import sys
import time
import urllib.request
import zipfile

USER_AGENT = "ocean-c2d-ndlkotenocr-lite/iiif-to-zip"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def image_services(manifest):
    """Yield (label, image service id or full image URL) per canvas."""
    if "sequences" in manifest:  # Presentation 2
        for canvas in manifest["sequences"][0]["canvases"]:
            resource = canvas["images"][0]["resource"]
            service = resource.get("service") or {}
            if isinstance(service, list):
                service = service[0] if service else {}
            yield canvas.get("label"), service.get("@id"), resource.get("@id")
    else:  # Presentation 3
        for canvas in manifest["items"]:
            body = canvas["items"][0]["items"][0]["body"]
            service = (body.get("service") or [{}])[0]
            yield (canvas.get("label"), service.get("id") or service.get("@id"),
                   body.get("id"))


def parse_pages(spec, total):
    if not spec:
        return list(range(1, total + 1))
    pages = []
    for part in spec.split(","):
        start, _, end = part.partition("-")
        pages.extend(range(int(start), int(end or start) + 1))
    return [p for p in pages if 1 <= p <= total]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("manifest")
    ap.add_argument("out")
    ap.add_argument("--width", type=int, default=1600,
                    help="image width in pixels (default 1600)")
    ap.add_argument("--pages", help="canvas numbers, e.g. 1-7 or 1,3,5-9")
    args = ap.parse_args()

    manifest = json.loads(fetch(args.manifest))
    canvases = list(image_services(manifest))
    wanted = parse_pages(args.pages, len(canvases))
    digits = max(4, len(str(len(canvases))))

    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_STORED) as archive:
        for number in wanted:
            _label, service, full = canvases[number - 1]
            if service:
                url = f"{service.rstrip('/')}/full/{args.width},/0/default.jpg"
            else:
                url = full
            data = fetch(url)
            name = f"{number:0{digits}d}.jpg"
            archive.writestr(name, data)
            print(f"{name} <- {url} ({len(data)} bytes)", file=sys.stderr)
            time.sleep(0.5)  # be polite to the image server
        archive.writestr("source.txt", f"IIIF manifest: {args.manifest}\n"
                         f"Canvases: {args.pages or 'all'}\nWidth: {args.width}\n")
    print(f"wrote {args.out}: {len(wanted)} pages", file=sys.stderr)


if __name__ == "__main__":
    main()
