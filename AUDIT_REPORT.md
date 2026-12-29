# ShopSphere engineering audit

> Historical review of the native build. See the [portfolio release](CHANGELOG.md) for subsequent changes and [current verification](README.md#verification) for Docker results.

29 December 2026 · Local development build · Alembic revision 002

**Verdict** — The customer and administrator acceptance journeys passed against a fresh native stack. The demo is suitable for local use. Commercial deployment remains blocked by unverified external payment, infrastructure and operational dependencies.

The baseline was the original 41-section ShopSphere brief supplied as Pasted markdown.md, including the 31 customer steps, 13 administrator steps and failure cases in section 37. I reviewed the workspace source tree directly. It had no project Git history. The earlier delivery and performance reports are historical evidence. All results below come from this audit.

## What changed

Severity reflects the consequence if the defect occurs. High covers money, inventory, access or a blocked purchase. Medium covers incorrect data, reliability or recovery. Low covers usability and documentation. No live payment or deployment was attempted.

| Severity | Finding | Implemented fix and evidence |
|---|---|---|
| High | Reservation erased the buyer's basket before payment. Failure and expiry required rebuilding it. | Revision 002 links a cart to a pending order. GET cart returns its frozen quote. A new key or edit gets 409. Capture subtracts purchased units. Failure, expiry and unpaid cancellation retain items and release the coupon. Reorder fills missing quantities. Tested failed payment, retry, duplicate checkout, successful capture and browser resume. |
| High | Operators could continue processing or ship a fully refunded purchase. | Processing and shipping require a positive paid balance after processed and outstanding refunds. Tracking can still record delivery for an already shipped parcel. Regression covers full refund, replay, attempted processing and cancellation. |
| High | Partial sandbox configuration could consume a reservation. A timeout could strand a payment, while the newest ten rows monopolized reconciliation. | Validate all test settings before checkout. Persist a unique receipt before gateway I/O. Recover a unique matching order by receipt and recheck state after initiation. Poll oldest checks first with row claims, bounded concurrency and separate error handling. Tested a lost response with a synthetic provider. |
| High | Sandbox refunds stopped at a manual review record. Outstanding amounts could be overlooked. | Queue refunds, reserve the amount under the order lock, submit a stable provider key and poll pending refunds. Validate identity, currency, receipt and amount. Only a confirmed transition credits the balance. Simulated timeout, retry, pending, processed and repeated polling. Existing REVIEW rows stay manual. |
| High | A second distinct capture looked identical to a replay. Signed malformed payloads could cause a server error. | Check event structure, field types and amount before settlement. Record an additional capture for operator review without another sale. Signed replay, different capture, malformed JSON, wrong amount and out-of-order failure tests passed. |
| High | Concurrent administrator edits could invalidate each other's authority. Password reset and reset issuance took locks in opposite order. | Serialize role edits, recheck the acting admin, revoke sessions and clear reset codes on target changes. Lock the account before consuming codes. Added staff denials, invalid credential handling and logout-all checks. The exact simultaneous admin-demotion interleaving was reviewed in code only. |
| Medium | The daily report could repeat on retry and covered an incomplete day. Broken outbox payloads could block later mail. Invoice repair could include late captures. | Use a unique outbox key per admin and completed UTC day, retry unreadable payloads within the normal limit and require a confirmed timeline entry for invoice repair. Added registration confirmation, verified SMTP TLS context and configurable task timeout. Concurrent summary test and real Mailpit delivery passed. |
| Medium | Empty result pages lost total counts. Related links could point to products lacking variants. Name edits erased preferences. | Keep accurate totals on out-of-range pages, exclude missing variants, check archived review and upload targets, and preserve omitted preferences. Database tests cover pagination and profile changes. |
| Medium | Login and cart updates evicted unrelated catalogue entries. Date filtering wrapped the indexed order timestamp. | Narrow invalidation to writes affecting projections, filter on UTC half-open timestamp ranges and index order dates, price and image lookups and recovery queues. No causal speedup is claimed. |
| Medium | Readiness accepted any migration revision. Storage outages looked like missing files. Some database and framework errors bypassed structured responses. | Require 002 for readiness. Distinguish invalid input, missing images and unavailable dependencies. Preserve HTTP exception headers. Add money and lifecycle constraints. A disposable upgrade retained an existing user and cart. |
| Medium | The browser exposed mock controls for non-mock orders, hid older records and lacked order recovery. | Added pending-order resume, password recovery, reorder, customer and order pagination and inventory paging. Corrected coupon end dates to the end of the selected Indian calendar day. Chromium covered checkout, payment, cancellation, reorder, delivery, return, refund, paging and mobile overflow. |
| Medium | Test uploads could reach configured storage. Local proxy settings broke acceptance. Browser errors could be printed without failing the run. | Isolate test files and credentials, use direct loopback HTTP, support CHROMIUM_PATH and fail on page errors. Screenshots are opt-in. The clean run used a separate virtual environment. |
| Medium | Native setup left SMTP disabled. Compose could inherit incompatible native database names and start Beat ahead of workers. ECS stability alone did not prove the requested revision was running. | Generate a loopback SMTP setting, match Compose database names, check worker ping before Beat and verify the deployed task ARN. CI now checks a disposable migration round trip, generated references and JavaScript syntax. Compose configuration passed. Container and workflow execution remain unverified. |
| Low | Earlier guidance described immediate basket clearing, additive reorder and manual-only sandbox refunds. | Updated architecture, payment, lifecycle, cache, testing, database and training notes. Regenerated OpenAPI, HTTP index, ER diagram and Postman files. Regeneration produced identical files on a second run. |

## Scope and verification

Reviewed the 14 application Python files, both migration revisions and initial SQL, test fixtures and load scenarios, setup and verification scripts, demo HTML/CSS/JS, Docker and Make files, workflows, monitoring and proxy configuration, Postman artifacts and documentation. The design uses 29 application tables. Role permissions are fixed in code. Order lines, status history and request keys implement reservations, tracking and idempotency without separate tables for each concept. The API uses direct resources and lists. The brief's example success envelope was not imposed on existing clients.

| Check | Observed result |
|---|---|
| Baseline | Initial runs hit missing database and Redis processes. With both services in the same isolated execution environment, the original 23 tests passed. Their success did not cover the findings above. |
| Fresh installation | Generated a new private environment file, installed the frozen lockfile in a fresh working copy, upgraded from empty, downgraded to base, reapplied migrations and seeded twice. Python 3.12.16, PostgreSQL 16.2, Redis 6.2.14, Uvicorn, Celery worker, Beat and Mailpit. |
| Automated suite | **32 passed, 0 failed.** 1,341 application statements, 82 missed, **93.89%** statement coverage. The 85% gate passed. Includes real PostgreSQL stock, coupon, settlement and refund races. [Coverage](docs/results/audit/pytest.txt) |
| API coverage | A separate instrumented pytest run recorded a 2xx response for each of 77 documented method and route pairs. Private metrics were also tested with and without credentials. [Status matrix](docs/results/audit/operations.txt). These are observed statuses, not exhaustive branch or authorization coverage. |
| Customer journey | Registered and verified through Mailpit, logged in, searched and filtered, saved to wishlist, added two items, applied a coupon, saved an address, selected express, reserved and replayed, captured twice, verified the receipt, stock and email, downloaded invoice, tracked delivery, submitted a verified review and completed a return. |
| Administrator journey | Logged in, read analytics, created a category and product, uploaded PNG, added a variant, adjusted inventory, created a coupon, processed shipment and delivery, approved pickup and receipt, confirmed the refund, restored inventory and net sales, and inspected audit history. Order 501 remained refunded after restart. [Clean stack log](docs/results/audit/clean-stack.txt) |
| Browser and Postman | Chromium 131 headless passed the extended browser workflow at desktop and 390 px mobile width. Newman ran 23 requests and 24 assertions with zero failures. Initial browser launcher and proxy failures were resolved using an explicit executable and direct local clients. |
| Persistence | Backup restored into a separate database with 554 orders. Order 501 was fully refunded. The source ledger check found zero mismatches. [Restore result](docs/results/audit/load-and-restore.txt) · [Populated migration check](docs/results/audit/migration.txt) |
| Quality and configuration | Ruff lint and format, MyPy on all 14 app files, Node syntax, frozen lock check, pip check and all Compose profiles passed. pip-audit reported no known vulnerabilities in the pinned runtime export at scan time. This does not certify the application or images. |
| Storage and payment | Local PNG transfer and a separate Moto S3 emulator round trip passed. Mock money movement ran end to end. Razorpay HTTP transport and provider outcomes used synthetic fixtures. No real gateway, MinIO or AWS account was used. |

### Load samples

Single native Uvicorn process and local services. Mixed traffic includes login, catalogue reads, analytics, basket writes, checkout and cancellation. The 10-user run lasted 12 seconds with 5 users added per second. The two catalogue runs lasted 18 seconds each with 10 users added per second. These development samples preceded the last error-handling and worker refinements.

| Concurrent users | Requests | HTTP failures | Requests/s | Median ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|
| 10 mixed | 681 | 0 | 57.46 | 4 | 15 | 150 |
| 50 readers | 2,993 | 0 | 167.75 | 2 | 16 | 61 |
| 100 readers | 4,967 | 0 | 278.37 | 2 | 35 | 86 |

[Load log](docs/results/audit/load-and-restore.txt) · [50 readers](docs/results/audit/locust50_stats.csv) · [100 readers](docs/results/audit/locust100_stats.csv). The host was shared. Results do not predict sustained production capacity. Locust and Newman emitted dependency deprecation warnings.

## Upgrade and remaining limits

1. Back up the database and media. Drain active checkouts and inspect pre-existing PENDING and REVIEW records before switching workers. Revision 001 removed pending basket lines and stored no recovery receipt. Revision 002 cannot reconstruct those missing records safely.
2. Apply `alembic upgrade head` before switching the API, worker and Beat. Verify readiness and reconcile balances. Downgrade removes recovery metadata. Use it only in a disposable database or after a reviewed recovery plan.
3. Docker Engine and its socket were absent. Compose was parsed with standalone Compose v2.39.4. Image startup, Nginx, Grafana, Prometheus, Redis 7, MinIO, GitHub Actions and ECS were not exercised as deployed services. The native tests used Redis 6.2.14. No cloud resources were provisioned.
4. Verify authenticated sandbox initiation, callbacks, ambiguous receipts, refund retries and manual incident handling on an approved test account before relying on the adapter. Failed refunds and additional captures require operator review. The browser demonstrates mock payment. Production checkout remains disabled.
5. SMTP delivery can duplicate if the worker dies after server acceptance. The courier and tax rules are simulated. One return case per order, fixed role permissions and proportional partial-return refunds remain design limits. Some responses use untyped collections. Access controls, rare interleavings, long-running schedules, large datasets and every browser combination have not been exhaustively tested.

For local reproduction follow [README](README.md) and [testing instructions](docs/TESTING.md). Run acceptance and load scripts only against disposable synthetic data.
