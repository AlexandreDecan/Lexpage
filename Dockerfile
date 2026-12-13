# syntax=docker/dockerfile:1

ARG DEBIAN_RELEASE=trixie
ARG NODE_MAJOR=26
ARG PYTHON_VERSION=3.14
ARG UV_VERSION=0.13.14

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv


# -------------------------------------------------------------------------------
# Frontend assets (CSS, precompiled Nunjucks templates, vendored libs). Official
# Node image, itself built on debian:${DEBIAN_RELEASE}-slim.
# -------------------------------------------------------------------------------
FROM node:${NODE_MAJOR}-${DEBIAN_RELEASE}-slim AS frontend

WORKDIR /app

COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci --no-audit --no-fund

COPY scripts ./scripts
COPY app ./app
RUN npm run build


# -------------------------------------------------------------------------------
# Common runtime: official Python image, itself built on
# debian:${DEBIAN_RELEASE}-slim (ships ca-certificates and tzdata).
# -------------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim-${DEBIAN_RELEASE} AS python-base

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/app/.venv

WORKDIR /app


# ------------------------------------------------------------------------------
# Python dependencies
# ------------------------------------------------------------------------------
FROM python-base AS builder

COPY --from=uv /uv /uvx /usr/local/bin/

ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_PYTHON=/usr/local/bin/python3 \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --group prod


# ------------------------------------------------------------------------------
# Development image (used by compose.yaml, source is bind-mounted).
# ------------------------------------------------------------------------------
FROM builder AS dev

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --all-groups

COPY --from=frontend /app/app ./app


# ------------------------------------------------------------------------------
# Production image: no build tooling, unprivileged user, gunicorn.
# ------------------------------------------------------------------------------
FROM python-base AS prod

RUN useradd --system --create-home --uid 10001 appuser

COPY --from=builder /app/.venv /app/.venv
COPY --from=frontend /app/app /app/app

WORKDIR /app/app

RUN install -d -o appuser -g appuser static_pub media_pub \
    && DJANGO_SETTINGS_MODULE=settings_build python manage.py collectstatic --noinput \
    && chown -R appuser:appuser static_pub media_pub

USER appuser

ENV DJANGO_SETTINGS_MODULE=settings_production \
    PORT=8000 \
    GUNICORN_WORKERS=3 \
    GUNICORN_TIMEOUT=30

EXPOSE 8000

# Access log on stdout ("docker compose logs web"): client address (X-Forwarded-For, set by the reverse proxy), request,
# status, response size and duration. GUNICORN_WORKERS and GUNICORN_TIMEOUT (seconds) can be set in the environment file.
CMD ["sh", "-c", "exec gunicorn --workers \"${GUNICORN_WORKERS}\" --timeout \"${GUNICORN_TIMEOUT}\" --access-logfile - --access-logformat '%({x-forwarded-for}i)s \"%(r)s\" %(s)s %(b)s %(L)ss' --bind \"0.0.0.0:${PORT}\" wsgi:application"]
