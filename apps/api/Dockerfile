# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

RUN pip install --no-cache-dir uv

WORKDIR /app
COPY apps/api/pyproject.toml apps/api/uv.lock ./apps/api/
RUN uv sync --directory /app/apps/api --frozen --no-dev --no-install-project

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/apps/api/.venv/bin:$PATH" \
    APEX_WORKSPACE_ROOT=/app/data/workspaces \
    APEX_ENV=production \
    PORT=8000

RUN groupadd --system --gid 1000 apex && \
    useradd --system --uid 1000 --gid apex --create-home --shell /usr/sbin/nologin apex && \
    mkdir -p /app/data/workspaces /app/data/benchmarks && \
    chown -R apex:apex /app

WORKDIR /app/apps/api
COPY --from=builder --chown=apex:apex /app/apps/api/.venv /app/apps/api/.venv
COPY --chown=apex:apex apps/api /app/apps/api
COPY --chown=apex:apex data/benchmarks/ecommerce_dirty.csv /app/data/benchmarks/ecommerce_dirty.csv
COPY --chown=apex:apex data/benchmarks/finance_multisheet.xlsx /app/data/benchmarks/finance_multisheet.xlsx
COPY --chown=apex:apex data/benchmarks/saas_metrics_dirty.csv /app/data/benchmarks/saas_metrics_dirty.csv

USER apex
EXPOSE 8000 7860

HEALTHCHECK --interval=20s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; p = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=3)"

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
