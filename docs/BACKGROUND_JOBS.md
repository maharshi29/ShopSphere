# Delivery semantics

```mermaid
flowchart TD
 A[Order transaction] --> B[(Encrypted outbox)]
 T[Single Beat scheduler] --> R[Redis broker] --> W[Celery worker]
 W --> L[Lock due unsent row]
 B --> L
 L --> S{SMTP accepted?}
 S -->|Yes| D[Set sent and erase payload]
 S -->|No| E[Increment attempts and defer]
 E --> F{Six failures?}
 F -->|No| B
 F -->|Yes| H[Inspect admin jobs]
```

Dispatch runs every four seconds in batches of up to 15. The first SMTP failure defers for 10 seconds, then doubles. Successful sends use a stable Message-ID. A worker crash between SMTP acceptance and commit can duplicate email. Exactly-once SMTP is not promised. Do not purge unsent rows when Redis restarts. Never put raw reset codes into task arguments.

Every 30 seconds maintenance releases expired holds, removes expired codes and repairs missing captured invoices. Low-stock threshold crossings enqueue mail inline. Every five minutes reconciliation checks sandbox captures. The daily summary covers the previous complete UTC day. A unique outbox key deduplicates each administrator and day. Use one Beat instance. TASK_SECONDS defaults to 120 with a soft limit ten seconds earlier. Sandbox polling claims ten rows of each kind at a time with a two-minute retry interval and four concurrent requests. Task retries use backoff with three retries and time limits. Worker jobs dispose loop-bound connections between synchronous Celery calls. SMTP currently holds an outbox lock during delivery, so increasing concurrency costs connections. A lease-and-claim design would reduce this cost.
