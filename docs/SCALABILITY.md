# Scaling decisions

Start with a workload, not a user-count claim. If a million registered users yield 1% active and each makes one request every ten seconds, the hypothetical mean is 1,000 requests per second. Flash sales may concentrate writes on one row. The measured local runs cannot establish capacity for that scenario.

Increase CPU or memory first when a single constrained process is the bottleneck. Horizontal API scaling requires shared signing keys, Redis, object storage, a load balancer and enough database connections. Budget replicas × processes × maximum connections per pool plus worker and migration headroom. Cap Argon2 login concurrency to protect memory. Pool exhaustion should trigger backpressure rather than unbounded retries.

Use primary reads for settlement and inventory. Read replicas can serve tolerant analytics after measuring replication lag. Replace deep OFFSET with keyset pagination. Precompute daily rollups, track refund corrections, and split cache invalidation by category. Measure the query plan at realistic catalogue sizes.

Extract outbound notification delivery first if teams need independent deployments. Version event payloads, introduce a stable event ID, record consumer completion and replay failures. Keep order and stock writes together until there is a tested cross-service reservation protocol and compensation plan.
