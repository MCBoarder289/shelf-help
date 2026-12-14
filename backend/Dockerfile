# Playwright's own base image already bakes in Chromium + all of its OS-level dependencies
# (fonts, shared libs, etc.) for the exact Playwright version below, so we don't need to run
# `playwright install --with-deps` (and its apt-get calls) at build time ourselves. Keep this
# tag in sync with the `playwright` version pinned in pyproject.toml/uv.lock.
FROM mcr.microsoft.com/playwright/python:v1.66.0-noble

# Install uv from its official distroless image rather than via pip.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# Install dependencies first so this layer is cached unless pyproject.toml/uv.lock change.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY . .

# --no-sync: the venv was already built at image-build time via `uv sync --frozen --no-dev`;
# skip re-checking/re-installing (which would otherwise pull in dev-only deps like ruff) on
# every container start.
CMD ["uv", "run", "--no-sync", "gunicorn", "--config", "shelfhelp_api/geventlet-config.py", "--workers=1", "--worker-class=gevent", "shelfhelp_api.app:app", "-t", "60", "--keep-alive", "60"]
