# Verification methodology

## Docker Compose

Follow the [quick start](../README.md#run-locally) and run `docker compose run --rm --build tests`. The containers keep PostgreSQL and Redis on their internal network. The host can run the live HTTP check with `uv run python scripts/acceptance.py` while the stack is running.

## Native setup

Install uv and Python 3.12. Run PostgreSQL 16, Redis and Mailpit locally on loopback ports 5432, 6379 and 1025. Use a disposable PostgreSQL login named `shop` with CREATEDB for tests. Create the `shop` database owned by that role. Run `python scripts/setup.py` and set POSTGRES_PASSWORD in your private .env to match the local role. Never grant CREATEDB to a production app.

```sh
uv sync --frozen
uv run alembic upgrade head
uv run python -m app.seed
uv run python -m pytest -q --cov=app --cov-report=term-missing
uv run ruff check .
uv run ruff format --check .
uv run mypy app
```

For a native demo, run these in separate terminals. Prefer Docker on Windows for Celery.

```sh
uv run uvicorn app.main:app --no-access-log
uv run celery -A app.worker:celery worker --pool=solo -l INFO
uv run celery -A app.worker:celery beat -l INFO
```

## Test isolation

tests/conftest.py creates a uniquely named PostgreSQL database with a fresh Alembic upgrade, seeds twice and drops only that test database on teardown. Redis DB 14 uses a database-specific key prefix. Tests disable configured gateway and object storage credentials and write uploads in disposable test directories. Do not point tests at shared infrastructure.

Read tests/test_shop.py in this order. Arithmetic and JWT tests are deterministic. The identity test reads the encrypted outbox inside the test process to avoid SMTP dependency. The catalogue test round-trips a valid generated PNG. The operations test reconciles a delivered order through refund. The race tests use independent ASGI requests and real PostgreSQL transactions. asyncio.gather creates competing attempts, without guaranteeing a particular interleaving. The signed webhook fixture is synthetic.

Coverage uses C tracing with thread and greenlet concurrency to follow SQLAlchemy context switches. It reports executed statements, not branch, browser or operational coverage. [Raw output](results/pytest.txt). The first default tracing run undercounted resumed coroutine bodies. Keep the configured tracer for comparability.

For a live HTTP test, use `uv run python scripts/acceptance.py` with API, Mailpit, Redis, Beat and worker running. It creates a unique customer, product and order each time. Inspect [earlier live results](results/clean-acceptance.txt).

## Browser check

Run against a seeded demo with no other active shoppers. The test changes synthetic order history. It waits for pending requests, checks the full buyer and admin journey, tests a 390-pixel viewport and fails on page errors or content security policy violations.

```sh
uv run --frozen --with playwright==1.66.1 playwright install chromium
uv run --frozen --with playwright==1.66.1 python scripts/browser_smoke.py
```

For an existing Chromium or Edge installation, set `CHROMIUM_PATH` to its executable and skip the install command. Set `SHOP_SCREENSHOTS=1` to refresh the README screenshots.

Regenerate API and database references with `uv run python -m scripts.reference`. Check Compose without a daemon using `docker compose --profile '*' config -q`. To reproduce the Python dependency audit, export all locked pins with `uv export --frozen --no-emit-project --no-hashes -o requirements-audit.txt` and run `uv run pip-audit --disable-pip --no-deps -r requirements-audit.txt`.
