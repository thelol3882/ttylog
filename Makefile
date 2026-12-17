.PHONY: env up down reset logs test lint fmt api-types

env:
	@test -f .env || cp .env.example .env

up: env
	docker compose up -d --build

down:
	docker compose down

reset:
	docker compose down --volumes

logs:
	docker compose logs -f

test:
	cd backend && uv run pytest -q
	cd web && pnpm test

lint:
	cd backend && uv run ruff check ttylog tests && uv run ruff format --check ttylog tests && uv run lint-imports
	cd web && pnpm lint && pnpm typecheck && pnpm i18n:check

fmt:
	cd backend && uv run ruff check --fix ttylog tests && uv run ruff format ttylog tests

api-types:
	cd web && pnpm api:types
