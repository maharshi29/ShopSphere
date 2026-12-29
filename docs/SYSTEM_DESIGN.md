# Designing the purchase path

```mermaid
flowchart TD
 A[Select variant] --> G{Signed in?}
 G -->|No| H[Hashed guest capability]
 G -->|Yes| U[User-owned basket]
 H --> M[Login and merge] --> U
 U --> Q[Validate current quantity]
 Q --> B[Persist one line per SKU]
 B --> C[Reprice and apply one coupon]
 C --> D[Select address and shipping]
 D --> E[Reserve in PostgreSQL]
```

A guest bearer secret gives access only to that basket. The login transaction locks it and combines quantities up to 99. Checkout rejects an excessive merged quantity. The authoritative price is the variant price read during checkout. The receipt intentionally stores the details needed after catalogue changes.

A synchronous API is appropriate when a shopper needs an order number immediately. Email can lag. Model the lag with an outbox rather than relying on the broker and database both succeeding. Database atomicity covers order, movements and messages. External side effects need their own deduplication. A recovery design must distinguish a failed request from an unknown outcome.

## Analytics definitions

The requested date range is inclusive by UTC order creation day. Customers is a current count of all customer-role users. Orders includes every attempt. Gross is the sum of charged totals including shipping and tax among paid orders excluding expired or cancelled orders. Refunds is the refunded balance of that same cohort. Net subtracts it. Average is rounded net per qualifying order. A returned order stays in the cohort. A cancelled paid order contributes neither gross nor its reversal. Past periods can change after a return. This is an order cohort report, unsuitable as a cash ledger.

Daily and monthly buckets use net. Top products count originally sold units grouped by name, including later returns. Category revenue allocates net by line subtotal share. Frequency counts paid qualifying orders per customer, limited to 100. Payment success is the percentage of attempts with a transaction ID. Cancellation rate counts CANCELLED attempts over all attempts. Empty cohorts can produce null rates. Low stock lists up to 100 current variants with at most five available.
