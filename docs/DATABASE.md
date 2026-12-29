# PostgreSQL handbook

[All fields and relationships](ER.md) · [Initial DDL](../migrations/versions/initial.sql) · [Revision 002](../migrations/versions/reliability.py)

| Aggregate | Tables and ownership |
|---|---|
| Identity | users owns sessions, tokens and addresses. Two partial unique indexes permit one shipping default and one billing default. |
| Merchandise | brands and self-referencing categories group products. images, variants and prices retain presentation and price history. |
| Shopping | carts belong to a user or a hashed guest secret. cart_items and wishlist use composite keys. coupons and redemptions hold quota. |
| Fulfilment | orders owns order_items, timeline, shipments and invoices. movements records stock changes. returns and return_items refer to purchased lines. |
| Settlement | payments uses order_id as its primary key. payment_events deduplicates events. refunds has one key per order and attempt. |
| Operations | outbox tracks delivery and audit records selected identity and operator actions. |

Foreign keys restrict deletion of referenced records. Only cart lines cascade with cart deletion. Archive products and deactivate users. Restrict financial DELETE permissions separately in a hosted deployment. Times use timestamptz and analytics groups by UTC creation date. India display dates follow the client.

## Useful checks

```sql
SELECT v.id, v.stock, v.reserved, sum(m.delta), sum(m.held)
FROM variants v JOIN movements m ON m.variant=v.id
GROUP BY v.id HAVING v.stock<>sum(m.delta) OR v.reserved<>sum(m.held);

SELECT o.id, o.total, p.status, p.refunded
FROM orders o JOIN payments p ON p.order_id=o.id
WHERE o.uid=1 ORDER BY o.id DESC LIMIT 10;

EXPLAIN (ANALYZE, BUFFERS)
SELECT id FROM products WHERE search @@ websearch_to_tsquery('english','laptop');
```

The [recorded plan](results/search-plan.txt) read nine shared buffers and chose a sequential scan over 201 rows. A GIN index becomes attractive on larger selective searches. The actual catalogue also matches substrings with ILIKE, which can still require scanning. Benchmark a trigram index before adding its write cost. The history index serves per-user reverse order reads. The partial expiry and dispatch indexes skip completed jobs. Reconcile ledger discrepancies before correcting quantities with a documented adjustment.

## Migrations and backups

Run `uv run alembic current`, create a reviewed SQL revision with `uv run alembic revision -m "add field"`, then `uv run alembic upgrade head`. Keep the initial SQL immutable. Split DDL per statement as asyncpg prepares one command at a time. The initial downgrade drops the entire application schema and is suitable only on disposable databases.

```bash
pg_dump -Fc -h 127.0.0.1 -U shop -d shop -f shop.dump
createdb -h 127.0.0.1 -U shop restored_shop
pg_restore --exit-on-error --no-owner -h 127.0.0.1 -U shop -d restored_shop shop.dump
psql -h 127.0.0.1 -U shop -d restored_shop -c 'select count(*) from orders'
```

Configure PGPORT when needed. Keep encrypted backups outside the repository, back up media separately, protect the encryption key, and disable mail workers during restore. Verify ledger, counts, migration revision and read paths in isolation before cutover.
