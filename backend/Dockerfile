# Imagen de la API de Recall para Render/Railway/Fly (con disco persistente).
# Build:  docker build -t recall-api .
# Run:    docker run -p 8000:8000 -e RECALL_ADMIN_TOKEN=... \
#                -v recall-data:/data -e RECALL_DB_PATH=/data/recall.db recall-api
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Las dependencias cambian poco: capa propia a partir del lockfile.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev


FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RECALL_API_HOST=0.0.0.0 \
    RECALL_API_PORT=8000 \
    RECALL_DB_PATH=/data/recall.db \
    RECALL_SEED_ON_START=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system recall \
    && useradd --system --gid recall --create-home recall \
    && mkdir -p /data \
    && chown recall:recall /data

WORKDIR /app
COPY --from=builder --chown=recall:recall /app /app
COPY --chmod=0755 docker-entrypoint.sh /usr/local/bin/recall-entrypoint

# Sin USER: el entrypoint ajusta el disco montado (root) y baja a `recall` con setpriv.
EXPOSE 8000

# `recall-api` viene del venv creado con `uv sync --frozen --no-dev` (está en PATH).
# Render/Railway inyectan PORT y `recall-api` lo prefiere a RECALL_API_PORT.
ENTRYPOINT ["recall-entrypoint"]
CMD ["recall-api"]
