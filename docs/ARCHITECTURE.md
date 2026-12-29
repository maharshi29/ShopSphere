# Architecture and decisions

A module contains its input models, router and closely related service functions. Follow a request from demo/app.js to app/main.py for correlation and error handling, through app/core.py for dependencies, into a domain service and back through the response serializer. DB.one can return an empty dictionary. DB.get raises 404. The transaction dependency commits before transmission or rolls back on exceptions. Failed sign-ins explicitly commit only an audit record. Payment initiation commits its claim before leaving the process.

## ADR 1 • One service and one relational database

Stock, orders, coupon claims and the notification outbox need one atomic commit. Splitting them across services would introduce distributed coordination. Module boundaries allow the mail worker to run independently. The cost is one shared schema and deployment cadence. See [system design](SYSTEM_DESIGN.md).

## ADR 2 • SQLAlchemy Core plus hand-written PostgreSQL

Text statements make locking, GIN search and aggregation visible. Values are bound parameters. Dynamic sorting and aggregation fragments come from fixed server choices. The trade-off is weaker compile-time checking than typed ORM models. Exercise SQL changes on PostgreSQL. The schema intentionally depends on jsonb, tsvector and row locks.

## ADR 3 • State and snapshots

One payment per order, one return with many lines and no split shipments. Order lines freeze SKU, price, category and name. Addresses are copied as JSON. The timeline doubles as shipment history. Reserved quantity is stored on the variant and individual holds are reconstructed from pending orders. Customer roles are fixed application permissions. These choices simplify the demo and limit marketplace use.

## ADR 4 • Retain the basket until capture

The basket points to one pending order. The quote displays the reserved snapshot and the browser offers Resume order. A matching checkout retry returns the existing receipt. Another checkout or an edit returns 409 until the reservation ends. On capture the transaction subtracts only purchased quantities. Any extra guest items merged during payment remain. Failure, cancellation before capture and expiry unlock the original lines. The coupon is removed when the hold ends and may be applied again if eligible. Reorder fills missing quantities up to the previous purchase at current prices and availability.
