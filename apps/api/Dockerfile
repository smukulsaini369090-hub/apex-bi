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
    APEX_ENV=production

RUN groupadd --system --gid 10001 apex && \
    useradd --system --uid 10001 --gid apex --create-home --shell /usr/sbin/nologin apex && \
    mkdir -p /app/data/workspaces && \
    chown -R apex:apex /app

WORKDIR /app/apps/api
COPY --from=builder --chown=apex:apex /app/apps/api/.venv /app/apps/api/.venv
COPY --chown=apex:apex apps/api /app/apps/api

USER apex
EXPOSE 8000

HEALTHCHECK --interval=20s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
