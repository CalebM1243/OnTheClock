# syntax=docker/dockerfile:1
# OnTheClock server image: the API and the phone dashboard. Build from the REPOSITORY
# ROOT (the dashboard comes from clients/):
#   docker build -f backend/Dockerfile -t ontheclock .
#   docker run --rm -p 8000:8000 ontheclock
# Deploying it: docs/DEPLOY.md.

# ---- dashboard: the phone page, built to static files ----------------------
FROM node:24-slim AS dashboard
WORKDIR /clients
COPY clients/package.json clients/package-lock.json ./
# --ignore-scripts: no package's install script runs (none is needed for the build).
# No cache mounts in this file: Railway's builder refuses any without its own
# service-specific id, and the image must build the same there and in CI.
RUN npm ci --no-audit --no-fund --ignore-scripts && npm cache clean --force
COPY clients/ ./
# Some pages are drawn into their HTML from data the server also answers from
# (clients/scripts/drawn-page-plugin.mjs): each such file is named here.
COPY backend/src/ontheclock/showcase/strategies.json /backend/src/ontheclock/showcase/
COPY backend/src/ontheclock/seasons_past/last_season.json /backend/src/ontheclock/seasons_past/
# The Chrome extension zip people install by hand is made here too, from the same source,
# and served at /app/extension/ (clients/scripts/publish-extension.mjs). It is the
# hand-install zip, never the web store one (no "key": Google sign-in would refuse it).
RUN npm run build:dashboard && npm run package:extension && node scripts/publish-extension.mjs \
    && test -s dist/dashboard/index.html \
    && test -s dist/dashboard/extension/ontheclock-extension.zip \
    && test -s dist/dashboard/extension/extension.json

# ---- build stage: resolve and install dependencies with uv -----------------
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0
WORKDIR /app

# Dependencies first, so code changes don't invalidate this layer.
COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
RUN uv sync --locked --no-default-groups --no-install-project --no-cache

COPY backend/src ./src
RUN uv sync --locked --no-default-groups --no-editable --no-cache

# ---- runtime stage: just Python, the virtualenv and the static files -------
FROM python:3.13-slim AS runtime
RUN useradd --create-home --uid 10001 app
COPY --from=build --chown=root:root /app/.venv /app/.venv
COPY --from=dashboard --chown=root:root /clients/dist/dashboard /app/dashboard
# Models and research findings a deploy brings along (docs/DEPLOY.md); in the
# repository the folder holds only its README.
COPY --chown=root:root deploy/bundle/ /app/bundle/
COPY --chown=root:root --chmod=755 backend/docker-entrypoint.sh /app/docker-entrypoint.sh
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ONTHECLOCK_ENVIRONMENT=production \
    ONTHECLOCK_DASHBOARD_DIR=/app/dashboard \
    FORWARDED_ALLOW_IPS="*" \
    ONTHECLOCK_CLIENT_IP_HEADER=X-Real-IP \
    NUMBA_CACHE_DIR=/app/numba-cache \
    NUMBA_CPU_NAME=generic \
    MALLOC_ARENA_MAX=2 \
    MALLOC_TRIM_THRESHOLD_=131072 \
    MALLOC_MMAP_THRESHOLD_=131072
# MALLOC_ARENA_MAX: fewer of glibc's per-thread memory pools, for the small plan.
# The two thresholds (the trailing underscore is part of glibc's names) hand freed memory
# back to the system sooner: 466 MB peak instead of 506 with four people on 512 MB.
# The whole-draft planner is compiled here, so that no draft waits for the compiler
# (about 5 s). "generic": code for any x86-64 or arm64 processor, since the machine that
# builds need not be the one that runs. The server's user owns the folder because numba
# only reads a cache it could also write to.
RUN python -c "from ontheclock.recommend import planner; planner.warm()" \
    && chown -R app:app /app/numba-cache
WORKDIR /home/app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '8000')}/healthz\", timeout=2)"]

# The entrypoint starts as root only to hand the data volume to the app user (Railway
# mounts volumes as root), then runs the command below as that user, never as root.
# The code, virtualenv and static files belong to root, so the server can't change them.
ENTRYPOINT ["/app/docker-entrypoint.sh"]

# Railway injects $PORT; default to 8000 locally. Client addresses come from the proxy's
# headers. FORWARDED_ALLOW_IPS="*" trusts any proxy, which is right behind Railway's
# edge, but then the web server takes the FIRST X-Forwarded-For entry, which the client
# writes. So the limits that count by address read ONTHECLOCK_CLIENT_IP_HEADER instead
# (X-Real-IP: Railway's edge always overwrites it). Elsewhere, set it to your proxy's
# own header, or unset it and set FORWARDED_ALLOW_IPS to the proxy's address.
# --no-access-log: a line per request would keep every client's address and draft or
# feed id in the host's logs; Railway's edge keeps its own HTTP log.
# --ws-max-size: the only message a client may send on the live channel is its hello
# (at most 2 KB). The web server reads a whole message into memory before the app can
# look at its size, and its default limit is 16 MB, so without this anyone could make
# the server hold 16 MB per connection before being told no.
CMD ["sh", "-c", "exec uvicorn ontheclock.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --proxy-headers --no-access-log --ws-max-size 4096"]
