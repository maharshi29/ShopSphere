> Historical build record. See [the audit report](AUDIT_REPORT.md) for the revised implementation and current test results.

# Local performance observations

One local Uvicorn process per comparison port, PostgreSQL 16.2, Redis 6.2.14, Python 3.12.16 and Locust on the same Linux x86-64 environment. The host reported AMD EPYC 9V45, nine visible processors and approximately 9.7 GiB visible memory. Shared resource quotas and background services were uncontrolled. Each trial lasted 18 seconds including a ramp of ten users per second. Users waited randomly 120–350 ms between tasks. No TLS, Internet latency or Docker overhead.

| Trial | Requests | Failures | Requests/s | Mean ms | Median ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10 catalogue, TTL 0 | 665 | 0 | 38.04 | 7.24 | 6 | 12 | 78 |
| 10 catalogue, TTL 45 | 674 | 0 | 37.85 | 4.37 | 3 | 6 | 74 |
| 50 catalogue, TTL 45 | 2987 | 0 | 167.21 | 3.80 | 2 | 7 | 28 |
| 100 catalogue, TTL 45 | 5041 | 0 | 281.94 | 5.91 | 3 | 22 | 84 |
| 10 mixed, TTL 45 | 975 | 0 | 54.64 | 9.83 | 4 | 11 | 430 |

All trials recorded 0% HTTP failures. The catalogue mix weighted listing, search and details 4:3:2. The mixed scenario also logged in ten accounts, read analytics and history, added items, quoted carts and ran 60 checkouts with cancellation. Login averaged 469 ms under synchronized load. Argon2 cost is deliberate. Bound login concurrency and measure memory before increasing replicas. The cached trial had lower median and p95 read times. Similar throughput at 10 users reflects think time. A precise hit ratio was not captured. Compare the cache counter between two scrapes on a repeat run.

```bash
uv run locust -f tests/locustfile.py --headless -u 10 -r 10 -t 18s --host http://127.0.0.1:8000 --csv local
```

Repeat at 50 and 100 for reads. For uncached reads launch another process on port 8001 with TTL=0. Set SHOP_WRITES=1 only on a fresh disposable seed for the mixed 10-user run. The write script assumes matching buyer and address IDs. [Raw CSV files](docs/results) and the [database search plan](docs/results/search-plan.txt) accompany this report. The trials preceded final response-schema refinements. Treat them as short development samples. Repeat with fixed arrival rates, a larger catalogue and longer steady-state windows before capacity planning.
