# syntax=docker/dockerfile:1.7
#
# NDL Koten OCR-Lite packaged for Ocean Protocol Compute-to-Data (C2D).
#
# Constraints imposed by Ocean Node (checked against its source):
#   - WORKDIR must be "/". The node runs `python $ALGO` where $ALGO is the
#     relative path "data/transformations/algorithm".
#   - The job runs as uid/gid 1000:1000. Only /data/outputs is writable
#     (plus /tmp).
#   - No network access at run time, so the model weights are baked in.
#
# The OCR source and weights are fetched from upstream at a pinned commit,
# so this repository does not redistribute them.

ARG UPSTREAM_COMMIT=39e076f3807840e44256eb8d0796301192a15b73

FROM scratch AS upstream
ARG UPSTREAM_COMMIT
ADD --keep-git-dir=false https://github.com/ndl-lab/ndlkotenocr-lite.git#${UPSTREAM_COMMIT} /

FROM python:3.11-slim-bookworm

# Shared libraries needed by onnxruntime / pillow / pypdfium2.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 libjpeg62-turbo libpng16-16 \
 && rm -rf /var/lib/apt/lists/*

# Upstream requirements.txt minus flet (GUI only, not needed by src/ocr.py).
COPY --from=upstream /requirements.txt /tmp/requirements.txt
RUN grep -v '^flet' /tmp/requirements.txt > /tmp/req-cli.txt \
 && pip install --no-cache-dir -r /tmp/req-cli.txt \
 && rm /tmp/requirements.txt /tmp/req-cli.txt

COPY --from=upstream /src/ /ndlkotenocr/src/
COPY --from=upstream /LICENCE /ndlkotenocr/LICENCE
COPY algorithm/c2d_entrypoint.py /ndlkotenocr/c2d_entrypoint.py

# Do not change: the node resolves $ALGO relative to "/".
WORKDIR /

ARG UPSTREAM_COMMIT
ENV PYTHONUNBUFFERED=1 \
    NDLKOTENOCR_HOME=/ndlkotenocr/src \
    NDLKOTENOCR_COMMIT=${UPSTREAM_COMMIT}

LABEL org.opencontainers.image.source="https://github.com/nakamura196/ocean-c2d-ndlkotenocr-lite" \
      org.opencontainers.image.description="NDL Koten OCR-Lite for Ocean Protocol Compute-to-Data" \
      org.opencontainers.image.licenses="CC-BY-4.0"

USER 1000:1000

CMD ["python", "/ndlkotenocr/c2d_entrypoint.py"]
