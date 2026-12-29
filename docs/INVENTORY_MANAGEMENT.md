# Inventory consistency

Available = stock − reserved. The CHECK constraint requires 0 ≤ reserved ≤ stock. The ledger stores signed changes to both fields. A cart read can be stale. A sale must pass through a fresh locked quote.

```mermaid
sequenceDiagram
 participant A as Buyer A
 participant D as PostgreSQL
 participant B as Buyer B
 A->>D: Lock variant with one available
 B->>D: Request same lock and wait
 A->>D: Increase reserved and commit
 D-->>B: Updated row with zero available
 B->>D: Roll back with conflict
```

At READ COMMITTED, two unprotected reads can both observe one. SELECT FOR UPDATE serializes writers. Checkout visits variants in ID order and locks the coupon before counting active redemptions. An update also checks resulting balances. A failure on any line rolls back the entire order. A payment event locks the order and payment together. Expiry uses SKIP LOCKED, so a busy row waits for the next interval. A capture after its deadline invokes expiry itself.

| Event | Stock delta | Reserved delta |
|---|---|---|
| Reserve q | 0 | +q |
| Capture | −q | −q |
| Unpaid cancellation | 0 | −q |
| Paid cancellation or sound return | +q | 0 |
| Damaged return | 0 | 0 |

A lock hierarchy reduces deadlocks but cannot eliminate them. Production retry logic should catch SQLSTATE 40P01 or 40001 outside the transaction and retry the whole unit with bounded jitter and the original key. Current unexpected database failures surface as a generic error. Use the ledger check in DATABASE.md and test_reservation_race.
