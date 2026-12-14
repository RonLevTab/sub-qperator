# syntax=docker/dockerfile:1
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13-slim AS app
COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra postgres --no-install-project
COPY sub_qperator ./sub_qperator
COPY bench ./bench
COPY profiles ./profiles
COPY templates ./templates
COPY data ./data
COPY results/summary.json ./results/summary.json
RUN uv sync --frozen --no-dev --extra postgres
COPY --from=web /web/dist ./web/dist

ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 \
    SUB_QPERATOR_DATA=/data SUB_QPERATOR_WEB=/app/web/dist
RUN useradd --create-home --uid 10001 desk && mkdir -p /data && chown desk /data
USER desk
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["sub-qperator", "serve", "--host", "0.0.0.0", "--port", "8000", "--data", "/data"]
