# HTTP reference

Use the interactive schema at /docs or /redoc. All prices and limits are integer paise. Supply JSON unless uploading a multipart file. A successful request returns the resource directly. An error includes success=false, error.code, error.message and request_id. Field validation reports field names without submitted secrets. The pending_order field on GET cart links a frozen basket to the order awaiting payment.

## Try a seeded account

Set DEMO_PASSWORD from your private .env in your shell. These examples use Bash and jq. Keep the token private.

```bash
base=http://127.0.0.1:8000/api/v1
curl "$base/products?q=laptop&minimum=100000&page=1"
token=$(curl -fsS "$base/auth/login" -H 'Content-Type: application/json' -d "$(jq -nc --arg p "$DEMO_PASSWORD" '{email:"buyer1@example.com",password:$p}')" | jq -r .access_token)
curl "$base/cart/items" -H "Authorization: Bearer $token" -H 'Content-Type: application/json' -d '{"variant":5,"qty":1}'
curl "$base/checkout" -H "Authorization: Bearer $token" -H "Idempotency-Key: $(uuidgen)" -H 'Content-Type: application/json' -d '{"address":1}'
```

Example checkout response on a fresh seed for variant 5 with standard delivery before any coupon

```json
{"id":501,"total":4530645}
```

A conflict can look like this

```json
{"success":false,"error":{"code":"HTTP_409","message":"Insufficient stock"},"request_id":"example"}
```

## Operation index

See openapi.json for types. Admin routes require a staff or administrator session. Guest baskets use X-Guest returned by POST cart/guest. Send that same header at login for a one-time merge.

| Method | Route | Handler | Group |
|---|---|---|---|
| POST | `/api/v1/auth/register` | Register | Identity |
| POST | `/api/v1/auth/verify` | Verify | Identity |
| POST | `/api/v1/auth/forgot` | Forgot | Identity |
| POST | `/api/v1/auth/reset` | Reset | Identity |
| POST | `/api/v1/auth/change` | Change | Identity |
| POST | `/api/v1/auth/login` | Login | Identity |
| POST | `/api/v1/auth/refresh` | Refresh | Identity |
| POST | `/api/v1/auth/logout` | Logout | Identity |
| POST | `/api/v1/auth/logout-all` | Logout All | Identity |
| GET | `/api/v1/users/me` | Profile | Identity |
| DELETE | `/api/v1/users/me` | Deactivate | Identity |
| PATCH | `/api/v1/users/me` | Update | Identity |
| GET | `/api/v1/users/sessions` | Sessions | Identity |
| GET | `/api/v1/admin/users` | Customers | Identity |
| PATCH | `/api/v1/admin/users/{uid}` | Edit User | Identity |
| GET | `/api/v1/addresses` | Addresses | Identity |
| POST | `/api/v1/addresses` | Save Address | Identity |
| PUT | `/api/v1/addresses/{aid}` | Save Address | Identity |
| DELETE | `/api/v1/addresses/{aid}` | Remove Address | Identity |
| DELETE | `/api/v1/users/sessions/{sid}` | End Session | Identity |
| GET | `/api/v1/categories` | Categories | Catalogue |
| GET | `/api/v1/brands` | Brands | Catalogue |
| POST | `/api/v1/admin/categories` | Category | Catalogue |
| POST | `/api/v1/admin/brands` | Brand | Catalogue |
| PUT | `/api/v1/admin/products/{pid}` | Product | Catalogue |
| DELETE | `/api/v1/admin/products/{pid}` | Archive | Catalogue |
| POST | `/api/v1/admin/products` | Product | Catalogue |
| POST | `/api/v1/admin/products/{pid}/variants` | Variant | Catalogue |
| PATCH | `/api/v1/admin/variants/{vid}` | Price | Catalogue |
| POST | `/api/v1/admin/inventory/{vid}` | Adjust | Catalogue |
| GET | `/api/v1/admin/inventory/{vid}` | Ledger | Catalogue |
| GET | `/api/v1/products` | Products | Catalogue |
| GET | `/api/v1/products/{pid}` | Detail | Catalogue |
| GET | `/api/v1/products/{pid}/reviews` | Reviews | Catalogue |
| PUT | `/api/v1/products/{pid}/reviews` | Review | Catalogue |
| DELETE | `/api/v1/products/{pid}/reviews` | Delete Review | Catalogue |
| PATCH | `/api/v1/admin/reviews/{rid}` | Moderate | Catalogue |
| PATCH | `/api/v1/admin/categories/{cid}` | Rename Category | Catalogue |
| GET | `/api/v1/admin/coupons` | Coupons | Shopping |
| POST | `/api/v1/admin/coupons` | Create Coupon | Shopping |
| PATCH | `/api/v1/admin/coupons/{code}` | Toggle | Shopping |
| POST | `/api/v1/cart/guest` | Guest | Shopping |
| GET | `/api/v1/cart` | View | Shopping |
| DELETE | `/api/v1/cart` | Clear | Shopping |
| POST | `/api/v1/cart/items` | Add Item | Shopping |
| PATCH | `/api/v1/cart/items/{vid}` | Change Item | Shopping |
| DELETE | `/api/v1/cart/items/{vid}` | Remove Item | Shopping |
| DELETE | `/api/v1/cart/coupon` | Remove Coupon | Shopping |
| PUT | `/api/v1/cart/coupon` | Apply | Shopping |
| GET | `/api/v1/wishlist` | Wishlist | Shopping |
| PUT | `/api/v1/wishlist/{vid}` | Wish | Shopping |
| DELETE | `/api/v1/wishlist/{vid}` | Unmark | Shopping |
| POST | `/api/v1/wishlist/{vid}/move` | Transfer | Shopping |
| GET | `/api/v1/admin/coupons/{code}/history` | Redemptions | Shopping |
| POST | `/api/v1/checkout` | Checkout | Orders |
| POST | `/api/v1/payments/{oid}/initiate` | Initiate | Orders |
| POST | `/api/v1/payments/{oid}/simulate` | Simulate | Orders |
| POST | `/api/v1/payments/webhooks/razorpay` | Webhook | Orders |
| GET | `/api/v1/orders` | History | Orders |
| GET | `/api/v1/admin/orders` | Search | Orders |
| GET | `/api/v1/orders/{oid}` | Details | Orders |
| GET | `/api/v1/orders/{oid}/invoice` | Download | Orders |
| POST | `/api/v1/orders/{oid}/cancel` | Cancel | Orders |
| POST | `/api/v1/admin/orders/{oid}/{status}` | Advance | Orders |
| POST | `/api/v1/admin/refunds/{oid}` | Partial | Orders |
| POST | `/api/v1/orders/{oid}/return` | Request Return | Orders |
| POST | `/api/v1/admin/returns/{oid}/{action}` | Receive | Orders |
| POST | `/api/v1/orders/{oid}/reorder` | Reorder | Orders |
| GET | `/api/v1/admin/analytics` | Analytics | Operations |
| GET | `/api/v1/admin/audit` | Audit | Operations |
| GET | `/api/v1/admin/jobs` | Jobs | Operations |
| GET | `/api/v1/admin/reconciliation` | Reconciliation | Operations |
| GET | `/api/v1/media/{name}` | Image | Media |
| POST | `/api/v1/admin/products/{pid}/images` | Upload | Media |
| POST | `/api/v1/users/photo` | Photo | Media |
| GET | `/health/live` | Live | Health |
| GET | `/health/ready` | Ready | Health |
