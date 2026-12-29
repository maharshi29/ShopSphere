# Cache and search

```mermaid
flowchart TD
 S[Validated search filters] --> E[Read database-specific epoch]
 E --> K{Cached projection?}
 K -->|Hit| J[Return JSON]
 K -->|Miss or offline| Q[PostgreSQL search and joins]
 Q --> G[Group visible variants and ratings]
 G --> P[Sort and page]
 P --> C[Write TTL if available] --> J
 U[Committed mutation] --> N[Replace epoch] --> E
```

Keys use shop, database name, random epoch and the digest of projection parameters. An old in-flight reader can only fill the old epoch. TTL defaults to 45 seconds. Catalogue, order, payment, admin and registration writes replace the shared epoch. Login, cart edits and wishlist changes preserve it. A Redis failure can leave old results visible until TTL after recovery. Quote and settlement always use PostgreSQL. Login, registration and forgot-password limits fail closed when Redis is unavailable. Redis also backs Celery, so mail can queue in PostgreSQL during outages.

For high load split epochs by domain, add single-flight fills with a short lease, instrument hit ratios per endpoint and jitter expiry. A catalogue stampede can slow reads but cannot grant more units. The full-text query combines websearch_to_tsquery with a partial name match. Category filtering matches the direct category only.
