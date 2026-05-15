.PHONY: help install dev test lint format type-check migrate up down logs shell clean

help:  ## Show this help.
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z_-]+:.*##/ { printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

install:  ## Install dev dependencies into a local venv.
	python -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -e ".[dev]"
	.venv/bin/pre-commit install || true

dev:  ## Run the API server with auto-reload (requires running Postgres).
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

test:  ## Run the test suite.
	pytest

test-unit:  ## Run only unit tests.
	pytest tests/unit

test-integration:  ## Run only integration tests.
	pytest tests/integration

lint:  ## Lint with ruff.
	ruff check app tests

format:  ## Auto-format with ruff.
	ruff format app tests
	ruff check --fix app tests

type-check:  ## Type-check with mypy.
	mypy app

migrate:  ## Apply database migrations.
	alembic upgrade head

migration:  ## Create a new auto-generated migration. Usage: make migration m="describe change"
	alembic revision --autogenerate -m "$(m)"

up:  ## Start the full stack with docker compose.
	docker compose up -d --build

down:  ## Tear down the docker compose stack.
	docker compose down

logs:  ## Tail API logs.
	docker compose logs -f api

shell:  ## Open a shell in the API container.
	docker compose exec api /bin/bash

clean:  ## Remove build artifacts and caches.
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
