# Changelog

## Security and licensing

Added the MIT license. Restricted profile images to their owners, limited upload rates, validated session identifiers and removed submitted field names from validation errors. Pinned workflow actions to commit IDs and extended Python package auditing to development tools. Existing installations should rerun `python scripts/setup.py` for the new Grafana password before starting Compose.

## Portfolio release

Added storefront content security and host policies, limited public writes, redacted credentials from configuration output and invalidated outstanding recovery codes on deactivation. Added regression tests, weekly dependency checks and a Docker quick start. The local Docker test run passed 40 tests with 94.04% application statement coverage.

## Audit revision

Added migration 002, deferred basket clearing, sandbox recovery and refund polling, improved authorization and notification handling, paginated operations screens and expanded regression coverage. See [AUDIT_REPORT.md](AUDIT_REPORT.md).

## 1.0.0 • Portfolio build

Introduces the local storefront and operations console, PostgreSQL schema, identity and session handling, stock and payment simulation, background email, tests, performance evidence and deployment examples.
