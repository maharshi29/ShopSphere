# Access boundaries

| Capability | Guest | Customer | Staff | Admin |
|---|---|---|---|---|
| Browse, search, reviews read | Yes | Yes | Yes | Yes |
| Basket | Guest secret | Own | Own | Own |
| Addresses, wishlist, sessions | No | Own | Own | Own |
| Current profile photo | No | Own | Own | Own |
| Images of active products | Yes | Yes | Yes | Yes |
| Order details, invoice, cancellation, request return | No | Own | Operational access | Operational access |
| Catalogue writes, fulfilment, moderation, return decisions | No | No | Yes | Yes |
| Roles, coupons, analytics, arbitrary partial refunds, audit | No | No | No | Yes |

Roles are fixed in users.role. Guards in app/core.py read the current role from PostgreSQL. An admin cannot edit their own role through the admin endpoint. Changes invalidate sessions. The shopper never supplies an owner ID at checkout. Order access checks the row owner even when a numeric ID is known. Staff can trigger economic effects through cancellations and returns, so review that grant before any shared deployment. Compare test_identity, test_guest_and_profile and test_operations.
