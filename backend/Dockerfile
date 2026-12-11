# syntax=docker/dockerfile:1
# OnTheClock backend image. Build from the backend/ directory:
#   docker build -t ontheclock-backend .
#   docker run --rm -p 8000:8000 ontheclock-backend

# ---- build stage: resolve and install dependencies with uv -----------------
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0
WORKDIR /app

# Dependencies first, so code changes don't invalidate this layer.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# ---- runtime stage: just Python and the virtualenv -------------------------
FROM python:3.13-slim AS runtime
RUN useradd --create-home --uid 10001 app
COPY --from=build --chown=app:app /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ONTHECLOCK_ENVIRONMENT=production \
    FORWARDED_ALLOW_IPS="*"
USER app
WORKDIR /home/app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '8000')}/healthz\", timeout=2)"]

# Railway injects $PORT; default to 8000 locally. Client addresses come from the proxy's
# headers. FORWARDED_ALLOW_IPS="*" trusts any proxy, which is right behind Railway's
# edge; if the port is ever exposed directly, set it to the proxy's address, or clients
# could fake their address and dodge the per-client request limit.
# --ws-max-size: the only message a client may send on the live channel is its hello
# (at most 2 KB). The web server reads a whole message into memory before the app can
# look at its size, and its default limit is 16 MB, so without this anyone could make
# the server hold 16 MB per connection before being told no.
CMD ["sh", "-c", "exec uvicorn ontheclock.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --proxy-headers --ws-max-size 4096"]
