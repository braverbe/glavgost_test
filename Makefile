# Короткие команды для разработки. Docker-команды работают без локального Python.
COMPOSE := docker compose
RUN     := $(COMPOSE) run --rm web

.DEFAULT_GOAL := help
.PHONY: help up down logs build shell migrate makemigrations test lint format typecheck check \
        sample-data import-sample

help: ## Показать список команд
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

up: ## Поднять всё окружение (db, redis, migrate, web, worker, beat)
	$(COMPOSE) up --build -d

down: ## Остановить окружение
	$(COMPOSE) down

logs: ## Логи web и worker
	$(COMPOSE) logs -f web worker

build: ## Пересобрать образы
	$(COMPOSE) build

shell: ## Django shell в контейнере
	$(RUN) python manage.py shell

migrate: ## Применить миграции
	$(RUN) python manage.py migrate

makemigrations: ## Создать миграции
	$(RUN) python manage.py makemigrations

test: ## Запустить тесты в контейнере
	$(RUN) pytest

lint: ## ruff check + проверка форматирования (локально, через uv)
	uv run ruff check .
	uv run ruff format --check .

format: ## Отформатировать код
	uv run ruff check --fix .
	uv run ruff format .

typecheck: ## mypy
	uv run mypy .

check: lint typecheck ## Все статические проверки

ROWS ?= 500000

sample-data: ## Сгенерировать data/orders.xlsx (по умолчанию 500 000 строк; make sample-data ROWS=10000)
	$(RUN) python manage.py generate_orders_file data/orders.xlsx --rows $(ROWS) --invalid-ratio 0.001

import-sample: ## Импортировать data/orders.xlsx синхронно (без HTTP и Celery)
	$(RUN) python manage.py import_orders data/orders.xlsx
