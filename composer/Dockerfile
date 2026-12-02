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
 && apt-get install -y --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/* \
 && addgroup --system --gid 10001 app \
 && adduser --system --uid 10001 --ingroup app app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY composer ./composer

# A worker only: it polls Temporal and serves no ports. The CLI runs as `python -m composer.cli`.
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYDANTIC_AI_NO_BANNER=1
USER app:app
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "composer.worker"]
