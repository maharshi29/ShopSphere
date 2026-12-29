# Observability lab

Run `docker compose --profile monitoring up -d`. Open Grafana on port 3000 as admin with DEMO_PASSWORD and choose ShopSphere operations. Prometheus scrapes the internal API every 15 seconds using METRICS_TOKEN. Nginx blocks /metrics. Keep all management ports private.

Generate traffic with a catalogue search, repeat it and place a simulated order. Inspect request count by route template, p95, cache hits, busy pool connections, active requests, order/payment outcomes and outbox sent, pending and failed counts. Per-process counters reset on restart. Business counters increment before commit and must never replace settlement reports. Celery results appear in task logs. The mail gauge covers outbox work only.

Suggested starting alerts for a test environment are nonzero exhausted mail rows, no successful readiness response for a minute, repeated payment review rows, or rising p95 and busy pool counts together. Establish thresholds under the intended workload. For example, graph sum(rate(shop_requests_total{status=~"5.."}[5m])) against all requests. JSON middleware emits route templates, request ID, duration in seconds, status, service, UID and error class. Correlate the X-Request-ID without logging raw credentials.
