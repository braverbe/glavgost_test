# Короткие команды для разработки. Docker-команды работают без локального Python.
COMPOSE := docker compose
RUN     := $(COMPOSE) run --rm web

.DEFAULT_GOAL := help
.PHONY: help up down logs build shell migrate makemigrations test lint format typecheck check

help: ## Показать список команд
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

up: ## Поднять всё окружение (db, redis, migrate, web, worker)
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
