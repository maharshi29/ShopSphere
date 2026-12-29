# ShopSphere

[![CI](https://github.com/maharshi29/ShopSphere/actions/workflows/ci.yml/badge.svg)](https://github.com/maharshi29/ShopSphere/actions/workflows/ci.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[Architecture](docs/ARCHITECTURE.md) · [API reference](docs/API_REFERENCE.md) · [Demo walkthrough](docs/DEMO_GUIDE.md) · [Security](SECURITY.md)

A FastAPI storefront and operations console for an Indian online store. ShopSphere models stock reservations, payments, deliveries, returns and refunds. The demo uses synthetic data, integer paise for money and simulated payments and shipping.

**What happens when two buyers reserve the last laptop?** The [concurrency test](tests/test_shop.py) sends two checkout requests against one unit in PostgreSQL. One buyer gets a reservation and the other gets a conflict. If payment fails, the unit becomes available again and the buyer keeps their basket.

![ShopSphere storefront with search, filters and product cards](docs/store.png)

## Run locally

Use Docker Desktop with Linux containers and Compose v2, plus Python 3.12 or 3.13. On Windows, `py -3.12` can replace `python`.

```sh
git clone https://github.com/maharshi29/ShopSphere.git
cd ShopSphere
python scripts/setup.py
docker compose up -d --build --wait
docker compose exec api python -m app.seed
```

Setup generates a private `.env` once. The API applies Alembic migrations at startup. Seed the empty database before registering. The [fixture](app/seed.py) creates 200 products, 400 variants, 104 accounts and 500 historical orders. Running it again skips an existing demo.

1. Open the [store](http://127.0.0.1:8080) and sign in as `buyer1@example.com`. Use the `DEMO_PASSWORD` value from your local `.env` for all seeded accounts.
2. Search for a laptop, choose a finish, add it to the bag and apply `SAVE10`. Reserve it and select **Simulate payment**.
3. In a separate browser profile, sign in as `admin@example.com`. Open **Manage orders** and follow the order through delivery. Try `staff1@example.com` to see the narrower staff permissions.

[API explorer](http://127.0.0.1:8000/docs) · [Readiness](http://127.0.0.1:8000/health/ready) · [Mailpit inbox](http://127.0.0.1:8025)

Use `docker compose down` to stop the stack while keeping its volumes. If you use a separate Compose project, include the same `-p` name in each command. See [troubleshooting](docs/TROUBLESHOOTING.md) for startup issues.

## Engineering decisions

| Problem | Implementation |
| --- | --- |
| Overlapping purchases | [Checkout](app/orders.py) stores the price snapshot, stock hold and coupon claim in one PostgreSQL transaction. A matching retry returns the same receipt. |
| Duplicate and delayed events | [Settlement](docs/PAYMENT_FLOW.md) records provider events, checks amounts and handles a late capture after expiry. |
| Background work | [Celery workers](app/worker.py) claim encrypted email records from a transactional outbox. Beat schedules retries and releases expired holds. |
| Access control | [Identity](app/auth.py) uses Argon2id, short-lived JWTs, rotating refresh tokens and revocable sessions. The API checks roles and resource ownership. |
| Reporting | [Analytics](app/analytics.py) aggregates revenue, refunds and inventory using PostgreSQL. Redis caches read results. |

```mermaid
flowchart LR
  Browser --> Nginx --> FastAPI
  FastAPI --> PostgreSQL[(PostgreSQL)]
  FastAPI --> Redis[(Redis)]
  Beat[Celery Beat] --> Redis
  Redis --> Worker[Celery worker]
  Worker --> PostgreSQL
  Worker --> Mailpit
```

![Administrator dashboard showing sales and stock for synthetic orders](docs/dashboard.png)

## Verification

The local Docker run passed **49 tests with 94.16% application statement coverage** using Python 3.12, PostgreSQL 16 and Redis 7. The [tests](tests/) exercise last-unit contention, coupon limits, duplicate payments, concurrent refunds, private media access, session revocation and unavailable dependencies. A separate [HTTP journey](scripts/acceptance.py) verifies order emails, stock balances and revenue after a full refund.

```sh
docker compose run --rm --build tests
```

The suite creates and drops its own randomly named database. The HTTP and browser checks change the seeded demo data. See [testing and native setup](docs/TESTING.md) for commands, [schema](docs/ER.md) for table relationships and [performance notes](PERFORMANCE_REPORT.md) for earlier synthetic load measurements.

## Scope

This is a local portfolio project by [Maharshi Patel](https://github.com/maharshi29). Keep the demo and its email inbox on a trusted machine. Live commerce is disabled. The [deployment guide](docs/DEPLOYMENT.md) describes a proposed AWS setup. No live payment processing or cloud deployment is claimed.

## License and security

Copyright © 2026 Maharshi Patel. ShopSphere is available under the [MIT License](LICENSE). Keep its copyright and permission notices with copies or substantial portions of the software. Third-party dependencies retain their own licenses.

Please use [private security reporting](https://github.com/maharshi29/ShopSphere/security/advisories/new) for security issues. Read the [security policy](SECURITY.md) before running the demo or contributing changes.
