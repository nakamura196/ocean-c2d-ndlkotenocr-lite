# ocean-c2d-ndlkotenocr-lite

[NDL Koten OCR-Lite](https://github.com/ndl-lab/ndlkotenocr-lite) (the National Diet Library's OCR for pre-modern Japanese books) packaged as an algorithm for [Ocean Protocol Compute-to-Data](https://docs.oceanprotocol.com/developers/compute-to-data).

It runs on CPU only, so it fits a small compute environment (tested with 2 CPUs / 2 GB RAM).

## What is in this repository

| Path | Purpose |
| --- | --- |
| `Dockerfile` | Container image. Fetches the OCR source and model weights from upstream at a pinned commit. |
| `algorithm/c2d_entrypoint.py` | The algorithm script. Ocean Node downloads it to `/data/transformations/algorithm` and runs it inside the image. |
| `scripts/iiif-to-zip.py` | Builds a page-image ZIP (the dataset format below) from a IIIF manifest. |
| `scripts/smoke-test.sh` | Runs the image the way Ocean Node does (uid 1000, no network) on a single page, a ZIP, and an unsafe ZIP that must be refused. |
| `.github/workflows/image.yml` | Builds the image for `linux/amd64`, runs the smoke test, and pushes it to `ghcr.io`. |

The image is published at `ghcr.io/nakamura196/ocean-c2d-ndlkotenocr-lite`.

## Registering it as an Ocean algorithm

Use these values in the algorithm publish form:

| Field | Value |
| --- | --- |
| File URL | `https://raw.githubusercontent.com/nakamura196/ocean-c2d-ndlkotenocr-lite/<commit>/algorithm/c2d_entrypoint.py` (pin a commit, not a branch) |
| Docker image | `ghcr.io/nakamura196/ocean-c2d-ndlkotenocr-lite` |
| Tag | a release tag such as `1.0.0` |
| Checksum | the image digest (`sha256:…`), shown in the summary of the workflow run that pushed the tag |
| Entrypoint | `python $ALGO` |

Pinning both the script URL and the image digest means that the algorithm a dataset owner approved cannot change afterwards.

## Inputs and outputs

A dataset file can be a single page image or a ZIP of page images. Ocean Node places inputs flat as `/data/inputs/<name>`, where `<name>` is the basename of the file URL, so the name can be missing or misleading (IIIF image URLs all end in `default.jpg`). Inputs are therefore recognised by their first bytes (JPEG, PNG, TIFF, JPEG 2000, BMP, ZIP), not by their names.

### ZIP datasets

To publish a whole book as one dataset, put its pages in a ZIP:

- Page images (`.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff`, `.jp2`, `.bmp`) anywhere in the ZIP. Inside the ZIP the extension is required.
- Pages are read in natural name order (`2.jpg` before `10.jpg`). Zero-padded names such as `0001.jpg`, `0002.jpg` are recommended.
- Folders are allowed, for example one folder per volume. The outputs keep the same folders.
- Other files, hidden files and `__MACOSX/` are skipped, so a README or licence file may be included.
- A ZIP is refused, and reported in `ocr-summary.json` under `refusedInputs`, if an entry would be written outside the extraction folder, if it has more than 200 pages, or if it is larger than 4 GB once extracted.

Plan the size against the compute environment: a page takes roughly 3–15 seconds on 2 CPUs, so a job limited to 600 seconds fits about 40–100 pages.

The job has no network access, so images have to be fetched before publishing. `scripts/iiif-to-zip.py` does this from a IIIF manifest (Presentation API 2 or 3), storing the canvases as `0001.jpg`, `0002.jpg`, … in canvas order:

```sh
scripts/iiif-to-zip.py https://dl.ndl.go.jp/api/iiif/2534020/manifest.json saitan.zip --pages 1-7 --width 1600
```

### Outputs

For each page, `/data/outputs` receives:

- `<name>.txt` — plain text
- `<name>.xml` — NDL layout XML
- `<name>_tei.xml` — TEI
- `<name>.json` — recognised lines with coordinates

plus `ocr-summary.json` with the number of lines and characters and the time taken for each page. A page that fails does not stop the others; it is marked `"ok": false`. The summary is rewritten after every page (`"finished": false` until the end), so it still shows the progress if the job runs out of time.

## Constraints from Ocean Node

- The working directory must be `/`, because `$ALGO` is the relative path `data/transformations/algorithm`.
- The job runs as uid/gid `1000:1000`. Only `/data/outputs` and `/tmp` are writable.
- There is no network access during the job, so the model weights are baked into the image.

## Local test

```sh
docker build -t ocean-c2d-ndlkotenocr-lite:local .
scripts/smoke-test.sh ocean-c2d-ndlkotenocr-lite:local
```

The sample pages are from 歳旦発句牒 (NDL Digital Collections, [pid 2534020](https://dl.ndl.go.jp/pid/2534020), public domain).

## Licence and attribution

- NDL Koten OCR-Lite, including its model weights, is © National Diet Library, Japan, and licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The image includes it unmodified (only the GUI dependency `flet` is left out), together with its `LICENCE` file at `/ndlkotenocr/LICENCE`. Outputs produced with it should credit "NDL Koten OCR-Lite (National Diet Library)".
- The files in this repository (Dockerfile, wrapper, scripts) are licensed under the MIT License. See `LICENSE`.
