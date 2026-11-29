# syntax=docker/dockerfile:1.7

ARG PYTHON_VERSION=3.13

# ---------------------------------------------------------------- base
FROM python:${PYTHON_VERSION}-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    MEDIA_ROOT=/var/app/media \
    STATIC_ROOT=/var/app/static

RUN groupadd --system --gid 1000 app \
    && useradd --system --uid 1000 --gid app --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /app /var/app/media /var/app/static \
    && chown -R app:app /app /var/app

WORKDIR /app

# ---------------------------------------------------------------- builder
# Зависимости ставятся отдельным слоем до копирования кода: правка кода не инвалидирует кэш.
FROM base AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

FROM builder AS builder-dev

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project

# ---------------------------------------------------------------- development
# Образ для docker-compose: dev-зависимости (pytest, ruff, mypy) и runserver с автоперезагрузкой.
FROM base AS development

COPY --from=builder-dev /opt/venv /opt/venv
COPY --chown=app:app . .
USER app

EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

# ---------------------------------------------------------------- production
FROM base AS production

COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app . .
USER app

# Настоящие SECRET_KEY и DATABASE_URL при сборке не нужны: collectstatic не ходит в БД.
RUN SECRET_KEY=build-only-collectstatic-key-0123456789-abcdefghijklmnop \
    DATABASE_URL=postgres://u:p@localhost/db \
    python manage.py collectstatic --noinput

# gunicorn берёт число воркеров из WEB_CONCURRENCY (обычно 2–4 на ядро).
ENV WEB_CONCURRENCY=4
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "scripts/healthcheck.py"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--access-logfile", "-"]
