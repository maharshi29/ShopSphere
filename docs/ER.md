# ShopSphere relations

```mermaid
erDiagram
    users {
        serial id
        text email
        text name
        text password
        text role
        boolean verified
        boolean active
        text photo
        jsonb preferences
        timestamptz created
    }
    sessions {
        serial id
        int uid
        text digest
        timestamptz created
        timestamptz expires
        boolean revoked
    }
    users ||--o{ sessions : uid
    tokens {
        text digest
        int uid
        text purpose
        timestamptz expires
    }
    users ||--o{ tokens : uid
    addresses {
        serial id
        int uid
        text line
        text city
        text state
        text pin
        text phone
        boolean shipping
        boolean billing
    }
    users ||--o{ addresses : uid
    categories {
        serial id
        text name
        int parent
    }
    categories |o--o{ categories : parent
    brands {
        serial id
        text name
    }
    products {
        serial id
        text name
        text slug
        text description
        int category
        int brand
        boolean featured
        boolean archived
        timestamptz created
        timestamptz updated
        tsvector search
    }
    categories ||--o{ products : category
    brands ||--o{ products : brand
    images {
        serial id
        int product
        text path
    }
    products ||--o{ images : product
    variants {
        serial id
        int product
        text sku
        jsonb attributes
        bigint price
        bigint original
        int stock
        int reserved
    }
    products ||--o{ variants : product
    prices {
        serial id
        int variant
        bigint price
        timestamptz created
    }
    variants ||--o{ prices : variant
    coupons {
        text code
        text kind
        bigint amount
        bigint minimum
        bigint cap
        timestamptz expires
        int quota
        int per_user
        int product
        int category
        boolean first_only
        boolean active
    }
    products |o--o{ coupons : product
    categories |o--o{ coupons : category
    carts {
        serial id
        int uid
        text guest
        text coupon
        int pending_order
    }
    users |o--o| carts : uid
    coupons ||--o{ carts : coupon
    orders |o--o| carts : pending_order
    cart_items {
        int cart
        int variant
        int qty
    }
    carts ||--o{ cart_items : cart
    variants ||--o{ cart_items : variant
    wishlist {
        int uid
        int variant
    }
    users ||--o{ wishlist : uid
    variants ||--o{ wishlist : variant
    orders {
        serial id
        int uid
        text request_key
        text fingerprint
        jsonb address
        text method
        bigint subtotal
        bigint discount
        bigint tax
        bigint shipping
        bigint total
        text status
        timestamptz created
        timestamptz expires
        timestamptz delivered
    }
    users ||--o{ orders : uid
    order_items {
        int order_id
        int variant
        int product
        int category
        text sku
        text name
        bigint price
        int qty
    }
    orders ||--o{ order_items : order_id
    variants ||--o{ order_items : variant
    products ||--o{ order_items : product
    categories ||--o{ order_items : category
    movements {
        serial id
        int variant
        int order_id
        int delta
        int held
        text reason
        timestamptz created
    }
    variants ||--o{ movements : variant
    orders |o--o{ movements : order_id
    redemptions {
        int order_id
        text code
        int uid
        boolean released
    }
    orders ||--o| redemptions : order_id
    coupons ||--o{ redemptions : code
    users ||--o{ redemptions : uid
    timeline {
        serial id
        int order_id
        text status
        timestamptz created
    }
    orders ||--o{ timeline : order_id
    payments {
        int order_id
        text provider
        text reference
        text transaction_id
        text status
        bigint amount
        bigint refunded
        timestamptz checked_at
        text receipt
        text extra_capture
    }
    orders ||--o| payments : order_id
    payment_events {
        text event
        int order_id
        text outcome
        timestamptz created
    }
    payments ||--o{ payment_events : order_id
    refunds {
        serial id
        int order_id
        text request_key
        bigint amount
        text status
        timestamptz created
        text provider_id
        timestamptz checked_at
    }
    payments ||--o{ refunds : order_id
    shipments {
        int order_id
        text tracking
        date eta
        text status
    }
    orders ||--o| shipments : order_id
    returns {
        int order_id
        text reason
        text status
        timestamptz created
    }
    orders ||--o| returns : order_id
    return_items {
        int order_id
        int variant
        int qty
    }
    returns ||--o{ return_items : order_id
    variants ||--o{ return_items : variant
    reviews {
        serial id
        int product
        int uid
        int rating
        text body
        boolean verified
        boolean visible
    }
    products ||--o{ reviews : product
    users ||--o{ reviews : uid
    outbox {
        serial id
        int uid
        text subject
        text payload
        int attempts
        timestamptz due
        timestamptz sent
        timestamptz created
        text dedup
    }
    users ||--o{ outbox : uid
    audit {
        serial id
        int uid
        text action
        timestamptz created
    }
    users |o--o{ audit : uid
    invoices {
        int order_id
        text body
    }
    orders ||--o| invoices : order_id
    order_items ||--o| return_items : purchased_line
```

See revisions 001 and 002 for keys, indexes, defaults and constraints. The return line must match the purchased order and variant pair.
