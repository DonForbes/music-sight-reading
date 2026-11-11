# syntax=docker/dockerfile:1

# — builder stage: resolve dependencies into a virtualenv —
FROM python:3.13-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,id=uv-cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# — runtime stage —
FROM python:3.13-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tini curl \
 && rm -rf /var/lib/apt/lists/* \
 && addgroup --system --gid 10001 app \
 && adduser --system --uid 10001 --ingroup app app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY sight_reading ./sight_reading

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8000
USER app:app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=10s --retries=3 CMD curl -sf "http://localhost:${PORT}/api/healthz" || exit 1
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sh", "-c", "exec uvicorn sight_reading.api:app --host 0.0.0.0 --port \"$PORT\""]
