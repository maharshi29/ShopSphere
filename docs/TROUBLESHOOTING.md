# Diagnostic checklist

| Symptom | Check | Recovery |
|---|---|---|
| API unhealthy | docker compose logs api db redis | Match the role password with the existing volume, run migrations and ping Redis. Do not delete volumes. |
| Email missing | Mailpit, worker logs, Beat schedule and admin/jobs | Confirm SMTP_HOST and one scheduler. Fix the cause before requeuing failed rows. |
| Login denied | Verification, account status, time and role | Use the latest emailed code. Wait for the next fixed rate window after 429. |
| Basket conflict | Availability, coupon dates and discounts | Remove the offending coupon, reduce quantity and refresh. |
| Checkout key conflict | Compare address, method and provider | Retry with the same payload or use a new key only for a new purchase. |
| Payment uncertain | Provider receipt, events and admin/reconciliation | Hold fulfilment. Reconcile before issuing another attempt. |
| Test DB cannot start | Role privilege or missing Redis DB index 14 | Use a local standalone Redis and a disposable role with CREATEDB. |
| Seed failed | Populated tables or advanced sequences | Use another empty demo database. Preserve existing data. |
| UI login expires | 15-minute access or page reload | Log in again. Existing customer carts are persisted. |
| CI smoke failure | Container logs and readiness path | Confirm Linux host networking and healthy service containers. |
| S3 upload fails | Bucket, endpoint, credentials, PNG type | Create the bucket and test a small true-colour PNG first. |

For MinIO, run the storage profile, sign in on port 9001 as shopsphere with STORAGE_PASSWORD and create the shopsphere bucket. Set COMPOSE_STORAGE_URL=http://storage:9000 in .env and recreate the API with the storage profile. Existing local uploads require separate migration. The MinIO image and console were not exercised here.
