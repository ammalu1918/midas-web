# syntax=docker/dockerfile:1
# One image for the web app and the agent. The web app starts the weekend data refresh itself with
# `uv run` inside a midas checkout, so both code bases and both virtual environments ship together.
# Build from the midas-web root with the midas checkout as a named context:
#   docker build -f deploy/Dockerfile --build-context midas=../midas -t midas-app .

FROM node:22-slim AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS deps
COPY --from=ghcr.io/astral-sh/uv:0.11.15 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/local/bin/python
# midas: its own environment, installed from the lock file.
WORKDIR /opt/midas-src
COPY --from=midas pyproject.toml uv.lock ./
RUN UV_PROJECT_ENVIRONMENT=/opt/venv-midas uv sync --frozen --no-dev --no-install-project
COPY --from=midas midas ./midas
COPY --from=midas scripts ./scripts
RUN UV_PROJECT_ENVIRONMENT=/opt/venv-midas uv sync --frozen --no-dev
# midas-web
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN UV_PROJECT_ENVIRONMENT=/opt/venv-web uv sync --frozen --no-dev --no-install-project
COPY backend/midas_web ./midas_web
RUN UV_PROJECT_ENVIRONMENT=/opt/venv-web uv sync --frozen --no-dev

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.15 /uv /usr/local/bin/uv
RUN useradd --system --uid 10001 --create-home app \
    && mkdir -p /data/midas && chown -R app:app /data
COPY --from=deps /opt /opt
COPY --from=deps /app /app
COPY --from=frontend /src/dist /app/frontend/dist
COPY deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
# `uv run` in the refresh uses the prebuilt environment and never reaches for the network.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv-midas UV_NO_SYNC=1 UV_PYTHON_DOWNLOADS=never \
    UV_CACHE_DIR=/tmp/uv-cache PYTHONUNBUFFERED=1 MIDAS_WEB_MIDAS_DIR=/data/midas
WORKDIR /data/midas
USER app
VOLUME /data
ENTRYPOINT ["entrypoint.sh"]
CMD ["/opt/venv-web/bin/uvicorn", "--factory", "midas_web.main:create_app_from_env", \
     "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
