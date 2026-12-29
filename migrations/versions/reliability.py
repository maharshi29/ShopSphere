"""Retain pending baskets and persist provider recovery and job state."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    for sql in (
        "ALTER TABLE carts ADD pending_order int UNIQUE REFERENCES orders",
        "ALTER TABLE payments ADD checked_at timestamptz, ADD receipt text UNIQUE, ADD extra_capture text",
        "ALTER TABLE refunds ADD provider_id text UNIQUE, ADD checked_at timestamptz",
        "ALTER TABLE outbox ADD dedup text UNIQUE",
        "ALTER TABLE orders ADD CONSTRAINT order_prices CHECK(subtotal>0 AND discount BETWEEN 0 AND subtotal AND shipping>=0 AND tax>=0)",
        "ALTER TABLE orders ADD CONSTRAINT order_status CHECK(status IN ('PENDING_PAYMENT','CONFIRMED','PROCESSING','SHIPPED','DELIVERED','CANCELLED','EXPIRED','RETURN_REQUESTED','RETURNED'))",
        "CREATE INDEX image_lookup ON images(product,id DESC)",
        "CREATE INDEX price_lookup ON prices(variant,id DESC)",
        "CREATE INDEX orders_created ON orders(created)",
        "CREATE INDEX refund_lookup ON refunds(checked_at NULLS FIRST,id) WHERE status IN ('QUEUED','PENDING')",
        "CREATE INDEX payment_lookup ON payments(checked_at NULLS FIRST,order_id) WHERE provider='razorpay' AND transaction_id IS NULL",
    ):
        op.execute(sql)


def downgrade():
    for index in (
        "payment_lookup",
        "refund_lookup",
        "orders_created",
        "price_lookup",
        "image_lookup",
    ):
        op.drop_index(index)
    op.execute(
        "ALTER TABLE orders DROP CONSTRAINT order_status, DROP CONSTRAINT order_prices"
    )
    op.execute("ALTER TABLE outbox DROP COLUMN dedup")
    op.execute("ALTER TABLE refunds DROP COLUMN provider_id, DROP COLUMN checked_at")
    op.execute(
        "ALTER TABLE payments DROP COLUMN checked_at, DROP COLUMN receipt, DROP COLUMN extra_capture"
    )
    op.execute("ALTER TABLE carts DROP COLUMN pending_order")
