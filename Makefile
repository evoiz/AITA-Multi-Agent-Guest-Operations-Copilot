# One documented command per task. Everything assumes the conda env is
# active (`conda activate AI`) and a `.env` exists (`cp .env.example .env`).

PY ?= python

.PHONY: help check check-all test evals live db migrate seed temporal worker api dashboard stack down

help:
	@grep -E '^[a-z-]+:.*?## .*$$' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | column -t -s "$$(printf '\t')"

# ------------------------------------------------------------------- checks

check: ## Run every offline check: unit tests, API tests, agent evals (no API key needed)
	$(PY) -m pytest -m "not live and not temporal"

check-all: ## Also run the Temporal workflow tests (downloads a test server on first run)
	$(PY) -m pytest -m "not live"

evals: ## Just the three scenario evaluations plus the failure paths
	$(PY) -m pytest -m eval

live: ## Run the evals against the real model (needs AGENT_MODEL + its API key)
	$(PY) -m pytest -m live

# --------------------------------------------------------------- local run

db: ## Start PostgreSQL and apply migrations
	docker compose up -d postgres
	docker compose run --rm migrate

migrate: ## Apply migrations against DATABASE_URL
	alembic upgrade head

seed: ## Load the synthetic seed data (idempotent)
	$(PY) -m scripts.seed

temporal: ## Start the Temporal dev server (UI at http://localhost:8233)
	temporal server start-dev

worker: ## Start the Temporal worker (runs the agent activities)
	$(PY) -m src.temporal.worker

api: ## Start the FastAPI API on :8000
	uvicorn src.main:app --reload --port 8000

dashboard: ## Start the React dashboard on :5173
	cd frontend && npm install && npm run dev

stack: ## Everything in Docker (postgres, temporal, migrate, api, worker, frontend)
	docker compose up --build

down: ## Stop the Docker stack
	docker compose down
