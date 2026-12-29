# Settlement boundary

```mermaid
flowchart TD
 M[Development simulator] --> O[Lock order and payment]
 W[Raw Razorpay webhook] --> H{Valid HMAC?}
 H -->|No| R[Reject]
 H -->|Yes| O
 O --> V{Amount and currency match?}
 V -->|No| R
 V -->|Yes| U{Unseen and unsettled?}
 U -->|No| I[Acknowledge duplicate]
 U -->|Yes| T{Capture in time?}
 T -->|Yes| S[Deduct and invoice]
 T -->|Late| L[Refund or queue compensation]
 T -->|Failure| F[Release hold]
```

The local simulation requires the buyer session and a mock payment. POST payments/{id}/simulate?outcome=AUTHORIZED, then CAPTURED or FAILED. Repeat to see deduplication. For delay, wait past the hold or use the isolated expiration test. After failure, reorder and start a fresh attempt. No card fields exist.

For sandbox experiments configure RAZOR_KEY beginning rzp_test_, RAZOR_SECRET and WEBHOOK_SECRET separately. Use provider razorpay in checkout, then POST payments/{id}/initiate. Configure an authorized test webhook for /api/v1/payments/webhooks/razorpay. The API verifies X-Razorpay-Signature over the untouched bytes, matches the stored provider reference and validates event status, amount and INR. Byte digest plus locked transaction ID guards replays. Reconciliation polls up to ten unmatched attempts in least-recently-checked order per run. Never expose the demo store publicly to test this.

[Official webhook verification guide](https://razorpay.com/docs/webhooks/validate-test/) · [SQLAlchemy async reference](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html) · [PostgreSQL locks](https://www.postgresql.org/docs/current/explicit-locking.html)

## Uncertain outcomes

Before the external order request the API commits a unique receipt. An uncertain response leaves a PENDING row. The worker looks up that exact receipt and validates reference, amount and currency. It never creates a second order during recovery. A missing or ambiguous result, legacy attempts without a receipt and additional captures need operator review. Inspect GET /api/v1/admin/reconciliation and compare provider records before any manual action. Treat an additional capture as a financial incident. Do not fulfil twice.

Mock refunds settle inside the order transaction. In sandbox mode new cancellation, return, administrator and late-capture refunds enter QUEUED. Beat polls every five minutes. The worker uses the same X-Refund-Idempotency key and receipt for retries, then polls a known refund ID. It verifies the provider ID, payment, receipt, amount and currency. Only PROCESSED credits the balance. PENDING, QUEUED, FAILED and legacy REVIEW amounts remain reserved against further refunds. A failed or ambiguous row requires checking the provider before changing local state. Never blindly resubmit under a new key.

These paths have synthetic transport and database tests. No live provider or public callback was used. Production checkout remains disabled. See [Razorpay refund APIs](https://razorpay.com/docs/api/refunds/) and [order lookup](https://razorpay.com/docs/api/orders/fetch-all/).
