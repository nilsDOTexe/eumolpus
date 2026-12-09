# Eumolpus: Studio web app + Kokoro + Chromium + FFmpeg, CPU only, fully offline at runtime.
# Licenses of everything in this image: /app/THIRD_PARTY_NOTICES.md and /app/licenses/.
#   docker compose up -d      then open http://localhost:8080

# --- 1. Studio front end ---------------------------------------------------------------------
FROM node:24-bookworm-slim AS studio
WORKDIR /src/studio
COPY studio/package.json studio/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY studio/ ./
RUN npm run build
# -> /src/eumolpus/server/static

# --- 2. Runtime ------------------------------------------------------------------------------
FROM python:3.12-slim-bookworm
LABEL org.opencontainers.image.licenses="MIT AND GPL-3.0-or-later AND GPL-2.0-or-later AND LGPL-2.1-or-later AND Apache-2.0 AND MPL-2.0" \
      org.opencontainers.image.description="Eumolpus: narrated training videos from HTML lessons. Third-party licenses: /app/THIRD_PARTY_NOTICES.md"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/opt/models \
    HF_HUB_DISABLE_TELEMETRY=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/browsers \
    EUMOLPUS_HOME=/data

RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 ffmpeg fontconfig fonts-dejavu-core fonts-liberation2 \
      fonts-noto-core fonts-noto-color-emoji fonts-lmodern fonts-crosextra-carlito fonts-crosextra-caladea \
      ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && fc-cache -f \
 && fc-list | grep -qi "Latin Modern Math"   # MathML (<math>) needs a math font; fail the build without it

WORKDIR /app
# CPU-only PyTorch first, so `pip install .` doesn't pull the CUDA build.
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.6"
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY licenses ./licenses
COPY studio/src/fonts/OFL.txt ./licenses/OFL-1.1-Geist.txt
COPY eumolpus ./eumolpus
COPY --from=studio /src/eumolpus/server/static ./eumolpus/server/static
RUN pip install . \
 && pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl \
 && python -m playwright install --with-deps --only-shell chromium \
 && rm -rf /var/lib/apt/lists/* \
 && { echo "# Debian packages (dpkg-query -W)"; dpkg-query -W; echo ""; echo "# Python packages (pip freeze)"; pip freeze; } > /app/licenses/packages.txt

# The voice model and all English voices are part of the image: nothing is downloaded later.
RUN eumolpus models --download && chmod -R a+rX /opt/models /opt/browsers
ENV HF_HUB_OFFLINE=1

RUN useradd --uid 1000 --create-home eumolpus && mkdir -p /data && chown eumolpus /data
USER eumolpus
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/status', timeout=4)"
CMD ["eumolpus", "serve", "--host", "0.0.0.0", "--port", "8080"]
