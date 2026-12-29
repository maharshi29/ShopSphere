# Checkout and returns

```mermaid
sequenceDiagram
 participant C as Client
 participant A as API
 participant D as PostgreSQL
 C->>A: Address, shipping and request key
 A->>D: Lock account and basket
 A->>D: Check prior key and fingerprint
 alt Matching retry
 D-->>A: Original order and total
 else First attempt
 A->>D: Lock variants and validate coupon quota
 A->>D: Hold units, snapshot lines, create payment and freeze basket
 end
 A-->>C: Order number and total
 C->>A: Initiate payment separately
```

A key is scoped to the customer. The fingerprint covers address ID, method and provider. The basket is server state, so even a changed basket with the same request and key returns the earlier receipt. Use a new key per buying intention. The mock reference is created locally during checkout. Razorpay initiation is separate. Only capture finalizes inventory and removes purchased quantities. Unpaid cancellation or expiry unlocks the basket. See [basket semantics](ARCHITECTURE.md).

```mermaid
stateDiagram-v2
 [*] --> PENDING_PAYMENT
 PENDING_PAYMENT --> CANCELLED: failure or cancel
 PENDING_PAYMENT --> EXPIRED: hold timeout
 PENDING_PAYMENT --> CONFIRMED: capture
 CONFIRMED --> CANCELLED: refund
 CONFIRMED --> PROCESSING
 PROCESSING --> CANCELLED: refund
 PROCESSING --> SHIPPED
 SHIPPED --> DELIVERED
 DELIVERED --> RETURN_REQUESTED
 RETURN_REQUESTED --> DELIVERED: rejected
 RETURN_REQUESTED --> RETURNED: received
```

The order tracks fulfilment. Payment fields separately express authorization, capture and refund. A shipped order cannot be cancelled. Tracking and estimated arrival are generated on shipment. The delivery timestamp starts the 14-day return clock.

```mermaid
flowchart TD
 R[Request with line quantities] --> V{Within window and purchased?}
 V -->|No| E[Reject request]
 V -->|Yes| A{Staff decision}
 A -->|Reject| D[Keep delivered state]
 A -->|Approve| P[Pickup] --> C[Receive]
 C --> Q{Damaged?}
 Q -->|Yes| F[Refund eligible amount]
 Q -->|No| S[Restock] --> F
 F --> T[Record returned state]
```

One request per order, including rejected requests. Omitting items requests every line. The received action accepts damaged=true for the whole request. The refund allocates the total including shipping in proportion to returned merchandise value, rounded half up to paise and capped by the unrefunded balance. A partial return still marks the order RETURNED. Real policies often require multiple return cases, separate tax allocation and per-line inspection.

## Pricing example

Amounts are paise. Eligible lines worth 100000 with SAVE10 receive 10000 off. No stacking. Apply minimum spend to the full subtotal, percentage to eligible lines, then cap by eligible value and configured maximum. The demo adds 5% of 90000 or 4500 plus 5900 standard delivery for a total of 100400. Standard is free at 150000 after discount. Express is 12900. Percentage rounding adds 5000 before integer division by 10000. These examples are teaching rules and require tax review.
