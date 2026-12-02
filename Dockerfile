FROM node:24-slim AS frontend

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY app ./app
COPY scripts ./scripts
RUN npm run build


FROM python:3.13-slim AS base

COPY --from=ghcr.io/astral-sh/uv:0.9.9 /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --group prod

COPY --from=frontend /app/app ./app


FROM base AS dev

RUN uv sync --locked --all-groups


FROM base AS prod

WORKDIR /app/app
RUN DJANGO_SETTINGS_MODULE=settings_build /app/.venv/bin/python manage.py collectstatic --noinput

RUN useradd --system --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app/app/static_pub

USER appuser

ENV PORT=8000 \
    GUNICORN_WORKERS=3

CMD ["sh", "-c", "exec /app/.venv/bin/gunicorn --workers \"${GUNICORN_WORKERS:-3}\" --bind \"0.0.0.0:${PORT:-8000}\" wsgi:application"]
