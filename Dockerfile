# The new interface: built here so the image needs no Node at run time.
FROM node:26-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9.5@sha256:f459f6f73a8c4ef5d69f4e6fbbdb8af751d6fa40ec34b39a1ab469acd6e289b7 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
# uv's cache in a build cache mount, not in the image (UV_LINK_MODE: files are copied out of the mount)
RUN --mount=type=cache,target=/root/.cache/uv UV_LINK_MODE=copy uv sync --frozen --no-dev --no-install-project
COPY slidesong ./slidesong
COPY --from=web /web/dist ./web
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 SLIDESONG_DATA=/data HF_HOME=/data/hf HOME=/data
EXPOSE 8096
# up when it answers at all: a name it is not told to answer to (SLIDESONG_ALLOWED_HOSTS) still gets a 400
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.error, urllib.request as u\ntry: u.urlopen('http://127.0.0.1:8096/api/config', timeout=4)\nexcept urllib.error.HTTPError as e: sys.exit(e.code >= 500)\nexcept Exception: sys.exit(1)"]
CMD ["uvicorn", "slidesong.app:app", "--host", "0.0.0.0", "--port", "8096"]
