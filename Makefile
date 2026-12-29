.PHONY: setup up migrate seed test lint format coverage demo monitoring logs down acceptance
setup:
	python scripts/setup.py
up: setup
	docker compose up -d --build --wait
migrate:
	docker compose exec api alembic upgrade head
seed:
	docker compose exec api python -m app.seed
test coverage:
	docker compose run --rm --build tests
lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy app
format:
	uv run ruff format .
demo: up
	$(MAKE) seed
monitoring: setup
	docker compose --profile monitoring up -d
logs:
	docker compose logs -f --tail 100
down:
	docker compose --profile '*' down
acceptance:
	uv run python scripts/acceptance.py
