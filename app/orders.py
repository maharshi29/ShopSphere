"""Order state changes, settlement and compensation share the order row lock."""

import hmac
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import Field

from .basket import Cart, Item, quote
from .catalog import move
from .config import cfg
from .core import (
    DB,
    Admin,
    Database,
    Input,
    Staff,
    User,
    digest,
    engine,
    outcomes,
    require,
)
from .providers import (
    LocalCourier,
    LocalMockPaymentProvider,
    RazorpaySandboxProvider,
    sandbox_ready,
    signed,
)
from .responses import Receipt

router = APIRouter(tags=["Orders"])
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=100)]


class Checkout(Input):
    model_config = {
        "json_schema_extra": {
            "examples": [{"address": 1, "method": "standard", "provider": "mock"}]
        }
    }
    address: int
    method: Literal["standard", "express"] = "standard"
    provider: Literal["mock", "razorpay"] = "mock"


class Return(Input):
    reason: str = Field(min_length=3, max_length=500)
    items: list[Item] = Field(default_factory=list, max_length=100)


class Refund(Input):
    amount: int = Field(gt=0)


transitions = {
    "PENDING_PAYMENT": {"CONFIRMED", "CANCELLED", "EXPIRED"},
    "CONFIRMED": {"PROCESSING", "CANCELLED"},
    "PROCESSING": {"SHIPPED", "CANCELLED"},
    "SHIPPED": {"DELIVERED"},
    "DELIVERED": {"RETURN_REQUESTED"},
    "RETURN_REQUESTED": {"RETURNED", "DELIVERED"},
}


async def transition(db: DB, o: dict, status: str):
    require(status in transitions.get(o["status"], set()), "Invalid transition", 409)
    await db.run(
        "update orders set status=:s,delivered=case when :s='DELIVERED' then coalesce(delivered,now()) else delivered end where id=:id",
        s=status,
        **o,
    )
    await db.run("insert into timeline(order_id,status) values(:id,:s)", s=status, **o)
    await db.mail(o["uid"], "Order " + status, f"Order SS-{o['id']} is now {status}.")
    outcomes.labels("order", status).inc()
    o["status"] = status


async def locked(db: DB, oid: int, user: dict | None = None) -> dict:
    o = await db.get(
        """select o.*,p.provider,p.reference,p.transaction_id,p.status payment,p.refunded from orders o join payments p on p.order_id=o.id where o.id=:oid for update of o,p""",
        oid=oid,
    )
    if user:
        require(user["id"] == o["uid"] or user["role"] in ("staff", "admin"))
    pending = await db.get(
        "select coalesce(sum(amount),0) n from refunds where order_id=:o and status in ('PENDING','QUEUED','REVIEW','FAILED')",
        o=oid,
    )
    o["outstanding"] = int(pending["n"])
    return o


async def lines(db: DB, oid: int):
    return await db.rows(
        "select * from order_items where order_id=:o order by variant", o=oid
    )


@router.post("/checkout", status_code=201, response_model=Receipt)
async def checkout(x: Checkout, key: Key, user: User, cart: Cart, db: Database):
    fingerprint = digest(x.model_dump_json())
    prior = await db.one(
        "select id,fingerprint,total from orders where uid=:uid and request_key=:k",
        uid=user["id"],
        k=key,
    )
    if prior:
        require(
            prior.pop("fingerprint") == fingerprint,
            "Key already used for another payload",
            409,
        )
        return prior
    require(
        cfg.mode != "production" and (x.provider == "mock" or sandbox_ready()),
        "Only development payments configured",
        503,
    )
    address = await db.get(
        "select * from addresses where id=:a and uid=:u", a=x.address, u=user["id"]
    )
    bill = await quote(db, cart, x.method, True)
    require(bill["total"] > 0, "Zero balance payment unsupported", 409)
    o = await db.get(
        """insert into orders(uid,request_key,fingerprint,address,method,subtotal,discount,tax,shipping,total,status,expires)
    values(:u,:k,:f,cast(:a as jsonb),:m,:subtotal,:discount,:tax,:shipping,:total,'PENDING_PAYMENT',:e) returning id,total""",
        u=user["id"],
        k=key,
        f=fingerprint,
        a=json.dumps(address),
        m=x.method,
        e=datetime.now(UTC) + timedelta(minutes=cfg.hold_minutes),
        **bill,
    )
    oid = o["id"]
    for item in bill["items"]:
        await move(db, item["variant"], 0, item["qty"], "Reserve", oid)
        await db.run(
            "insert into order_items values(:oid,:variant,:product,:category,:sku,:name,:price,:qty)",
            oid=oid,
            **item,
        )
    if cart["coupon"]:
        await db.run(
            "insert into redemptions(order_id,code,uid) values(:oid,:coupon,:uid)",
            oid=oid,
            **cart,
        )
    ref = (
        await LocalMockPaymentProvider().create(oid, o["total"])
        if x.provider == "mock"
        else None
    )
    await db.run(
        "insert into payments(order_id,provider,reference,status,amount) values(:id,:p,:r,'CREATED',:total)",
        p=x.provider,
        r=ref,
        **o,
    )
    await db.run(
        "insert into timeline(order_id,status) values(:id,'PENDING_PAYMENT')", **o
    )
    await db.run("update carts set pending_order=:o where id=:id", o=oid, **cart)
    return o


@router.post("/payments/{oid}/initiate")
async def initiate(oid: int, user: User, db: Database):
    o = await locked(db, oid, user)
    require(
        o["uid"] == user["id"]
        and o["status"] == "PENDING_PAYMENT"
        and o["expires"] > datetime.now(UTC),
        "Payment unavailable",
        409,
    )
    require(
        cfg.mode != "production" and (o["provider"] == "mock" or sandbox_ready()),
        "Payment unavailable",
        503,
    )
    if o["reference"]:
        return {"reference": o["reference"]}
    require(o["payment"] == "CREATED", "Reconcile pending attempt", 409)
    receipt = "shop-" + uuid4().hex
    await db.run(
        "update payments set status='PENDING',receipt=:r,checked_at=now() where order_id=:id",
        id=oid,
        r=receipt,
    )
    await db.conn.commit()
    ref = await RazorpaySandboxProvider().create(oid, o["total"], receipt)
    async with engine.begin() as conn:
        fresh = DB(conn)
        current = await locked(fresh, oid)
        require(
            current["reference"] in (None, ref), "Conflicting gateway reference", 409
        )
        await fresh.run(
            "update payments set reference=:r where order_id=:o", o=oid, r=ref
        )
    require(
        current["status"] == "PENDING_PAYMENT"
        and current["expires"] > datetime.now(UTC),
        "Payment unavailable",
        409,
    )
    return {"reference": ref}


async def refund(db: DB, o: dict, amount: int, key: str) -> dict:
    old = await db.one(
        "select * from refunds where order_id=:id and request_key=:k", id=o["id"], k=key
    )
    if old:
        require(old["amount"] == amount, "Different refund amount", 409)
        return old
    require(
        o["payment"] in ("CAPTURED", "PARTIALLY_REFUNDED")
        and 0 < amount <= o["total"] - o["refunded"] - o["outstanding"],
        "Invalid refund",
        409,
    )
    mock = o["provider"] == "mock"
    row = await db.get(
        "insert into refunds(order_id,request_key,amount,status) values(:id,:k,:a,:s) returning *",
        id=o["id"],
        k=key,
        a=amount,
        s="PROCESSED" if mock else "QUEUED",
    )
    if mock:
        await credit(db, o, amount)
    return row


async def credit(db: DB, o: dict, amount: int):
    await db.run(
        "update payments set refunded=refunded+:a,status=case when refunded+:a=amount then 'REFUNDED' else 'PARTIALLY_REFUNDED' end where order_id=:id",
        id=o["id"],
        a=amount,
    )
    await db.mail(
        o["uid"], "Refund confirmed", f"Refunded {amount} paise for SS-{o['id']}."
    )


async def finish_cart(db: DB, oid: int, paid: bool):
    cart = await db.one(
        "update carts set pending_order=null,coupon=null where pending_order=:o returning id",
        o=oid,
    )
    if cart and paid:
        # Preserve items merged from a guest session after reservation.
        await db.run(
            "delete from cart_items c using order_items i where c.cart=:id and i.order_id=:o and i.variant=c.variant and c.qty<=i.qty",
            o=oid,
            **cart,
        )
        await db.run(
            "update cart_items c set qty=c.qty-i.qty from order_items i where c.cart=:id and i.order_id=:o and i.variant=c.variant",
            o=oid,
            **cart,
        )


async def release(db: DB, o: dict, status: str, payment: str):
    pending = o["status"] == "PENDING_PAYMENT"
    if pending:
        await finish_cart(db, o["id"], False)
    await transition(db, o, status)
    for i in await lines(db, o["id"]):
        await move(
            db,
            i["variant"],
            0 if pending else i["qty"],
            -i["qty"] if pending else 0,
            status,
            o["id"],
        )
    await db.run("update redemptions set released=true where order_id=:id", **o)
    if pending:
        await db.run("update payments set status=:s where order_id=:id", s=payment, **o)
    elif o["refunded"] + o["outstanding"] < o["total"]:
        await refund(db, o, o["total"] - o["refunded"] - o["outstanding"], "cancel")


async def invoice(db: DB, o: dict):
    body = f"ShopSphere | DEMO INVOICE SS-{o['id']}\n{o['created']}\n{o['address']['line']}, {o['address']['city']}\nINR in paise\n"
    for i in await lines(db, o["id"]):
        body += f"{i['sku']} {i['name']} x {i['qty']} @ {i['price']}\n"
    for field in ("subtotal", "discount", "tax", "shipping", "total"):
        body += f"{field.upper()} {o[field]}\n"
    await db.run(
        "insert into invoices values(:id,:b) on conflict do nothing", id=o["id"], b=body
    )


async def settle(
    db: DB,
    o: dict,
    event: str,
    outcome: str,
    transaction: str,
    amount: int,
    currency: str,
):
    require(
        amount == o["total"] and currency == "INR", "Amount or currency mismatch", 400
    )
    stored = await db.one(
        "insert into payment_events(event,order_id,outcome) values(:e,:id,:s) on conflict do nothing returning event",
        e=event,
        id=o["id"],
        s=outcome,
    )
    if (
        stored
        and outcome == "CAPTURED"
        and o["transaction_id"]
        and transaction != o["transaction_id"]
    ):
        await db.run(
            "update payments set extra_capture=:t where order_id=:id",
            t=transaction,
            **o,
        )
        await db.audit(None, f"Additional capture on SS-{o['id']} requires review")
        return {"review": True}
    if not stored or o["transaction_id"]:
        return {"duplicate": True}
    pending = o["status"] == "PENDING_PAYMENT"
    if pending and o["expires"] <= datetime.now(UTC):
        await release(db, o, "EXPIRED", "CANCELLED")
        pending = False
    if outcome == "CAPTURED":
        await db.run(
            "update payments set status='CAPTURED',transaction_id=:t where order_id=:id",
            t=transaction,
            **o,
        )
        o["payment"] = "CAPTURED"
        if not pending:
            return await refund(db, o, amount, "late")
        await finish_cart(db, o["id"], True)
        for i in await lines(db, o["id"]):
            await move(db, i["variant"], -i["qty"], -i["qty"], "Sale", o["id"])
        await transition(db, o, "CONFIRMED")
        await invoice(db, o)
        await db.mail(
            o["uid"], "Payment confirmed", f"Received {amount} paise for SS-{o['id']}."
        )
    elif pending and outcome == "FAILED":
        await release(db, o, "CANCELLED", "FAILED")
        await db.mail(
            o["uid"],
            "Payment failed",
            "Your reservation was released. Start a new checkout to retry.",
        )
    elif pending and outcome == "AUTHORIZED":
        await db.run("update payments set status='AUTHORIZED' where order_id=:id", **o)
    outcomes.labels("payment", outcome).inc()
    return {"status": o["status"]}


@router.post("/payments/{oid}/simulate")
async def simulate(
    oid: int,
    outcome: Literal["CAPTURED", "FAILED", "AUTHORIZED"],
    db: Database,
    user: User,
):
    require(cfg.mode != "production")
    o = await locked(db, oid, user)
    require(o["provider"] == "mock" and o["uid"] == user["id"])
    return await settle(
        db, o, f"mock:{oid}:{outcome}", outcome, f"txn_{oid}", o["total"], "INR"
    )


@router.post("/payments/webhooks/razorpay")
async def webhook(
    request: Request, db: Database, x_razorpay_signature: Annotated[str, Header()]
):
    body = await request.body()
    require(
        cfg.webhook_secret
        and cfg.mode != "production"
        and hmac.compare_digest(
            signed(body, cfg.webhook_secret).encode(), x_razorpay_signature.encode()
        ),
        "Invalid signature",
        401,
    )
    try:
        data = json.loads(body.decode())
    except (ValueError, RecursionError):
        raise HTTPException(400, "Invalid webhook JSON") from None
    require(
        isinstance(data, dict) and isinstance(data.get("event"), str),
        "Invalid event",
        400,
    )
    if data.get("event") not in (
        "payment.captured",
        "payment.failed",
        "payment.authorized",
    ):
        return {"ignored": True}
    try:
        p = data["payload"]["payment"]["entity"]
    except (KeyError, TypeError):
        raise HTTPException(400, "Missing payment") from None
    require(
        isinstance(p, dict)
        and all(
            isinstance(p.get(k), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", p[k])
            for k in ("status", "id", "order_id", "currency")
        )
        and type(p.get("amount")) is int,
        "Invalid payment",
        400,
    )
    row = await db.get(
        "select order_id from payments where provider='razorpay' and reference=:r",
        r=p["order_id"],
    )
    o = await locked(db, row["order_id"])
    require(data["event"] == "payment." + p["status"], "Status mismatch", 400)
    return await settle(
        db,
        o,
        digest(body.decode()),
        p["status"].upper(),
        p["id"],
        p["amount"],
        p["currency"],
    )


@router.get("/orders")
async def history(user: User, db: Database, offset: int = 0):
    return await db.rows(
        "select id,status,total,created from orders where uid=:id order by id desc limit 50 offset :start",
        start=max(0, offset),
        **user,
    )


@router.get("/admin/orders")
async def search(user: Staff, db: Database, q: str = "", offset: int = 0):
    return await db.rows(
        "select id,status,total,created,uid from orders where cast(id as text)=:q or status ilike '%'||:q||'%' order by id desc limit 50 offset :start",
        q=q,
        start=max(0, offset),
    )


@router.get("/orders/{oid}")
async def details(oid: int, user: User, db: Database):
    o = await locked(db, oid, user)
    o.pop("request_key")
    o.pop("fingerprint")
    o["items"] = await lines(db, oid)
    o["timeline"] = await db.rows(
        "select * from timeline where order_id=:o order by id", o=oid
    )
    o["shipment"] = await db.one("select * from shipments where order_id=:o", o=oid)
    o["return"] = await db.one("select * from returns where order_id=:o", o=oid)
    o["refunds"] = await db.rows(
        "select amount,status from refunds where order_id=:o", o=oid
    )
    return o


@router.get("/orders/{oid}/invoice")
async def download(oid: int, user: User, db: Database):
    await locked(db, oid, user)
    i = await db.get("select body from invoices where order_id=:o", o=oid)
    return Response(
        i["body"],
        media_type="text/plain",
        headers={"Content-Disposition": f"attachment; filename=SS-{oid}.txt"},
    )


@router.post("/orders/{oid}/cancel")
async def cancel(oid: int, user: User, db: Database):
    o = await locked(db, oid, user)
    await release(db, o, "CANCELLED", "CANCELLED")
    return {"status": o["status"]}


@router.post("/admin/orders/{oid}/{status}")
async def advance(
    oid: int,
    status: Literal["PROCESSING", "SHIPPED", "DELIVERED"],
    user: Staff,
    db: Database,
):
    o = await locked(db, oid)
    require(o["status"] != "RETURN_REQUESTED", "Use returns endpoint", 409)
    if status in ("PROCESSING", "SHIPPED"):
        require(
            o["payment"] in ("CAPTURED", "PARTIALLY_REFUNDED")
            and o["refunded"] + o["outstanding"] < o["total"],
            "Payment required",
            409,
        )
    await transition(db, o, status)
    if status == "SHIPPED":
        tracking, days = LocalCourier().ship(oid, o["method"])
        await db.run(
            "insert into shipments values(:o,:t,:e,'SHIPPED')",
            o=oid,
            t=tracking,
            e=datetime.now(UTC).date() + timedelta(days=days),
        )
    if status == "DELIVERED":
        await db.run("update shipments set status='DELIVERED' where order_id=:o", o=oid)
    return {"status": status}


@router.post("/admin/refunds/{oid}")
async def partial(oid: int, x: Refund, key: Key, user: Admin, db: Database):
    o = await locked(db, oid)
    require(o["provider"] == "mock" or sandbox_ready(), "Sandbox unavailable", 503)
    return await refund(db, o, x.amount, "admin:" + key)


@router.post("/orders/{oid}/return")
async def request_return(oid: int, x: Return, user: User, db: Database):
    o = await locked(db, oid, user)
    require(
        not await db.one("select order_id from returns where order_id=:o", o=oid),
        "Return already requested",
        409,
    )
    require(
        o["delivered"]
        and o["delivered"] + timedelta(days=cfg.return_days) >= datetime.now(UTC),
        "Outside return window",
        409,
    )
    await transition(db, o, "RETURN_REQUESTED")
    await db.run(
        "insert into returns(order_id,reason,status) values(:o,:r,'REQUESTED')",
        o=oid,
        r=x.reason,
    )
    purchased = {i["variant"]: i["qty"] for i in await lines(db, oid)}
    selected = {i.variant: i.qty for i in x.items} or purchased
    require(not x.items or len(selected) == len(x.items), "Duplicate variant", 409)
    for vid, qty in selected.items():
        require(qty <= purchased.get(vid, 0), "Invalid quantity", 409)
        await db.run("insert into return_items values(:o,:v,:q)", o=oid, v=vid, q=qty)
    return selected


@router.post("/admin/returns/{oid}/{action}")
async def receive(
    oid: int,
    action: Literal["APPROVED", "REJECTED", "PICKED_UP", "RECEIVED"],
    user: Staff,
    db: Database,
    damaged: bool = False,
):
    o = await locked(db, oid)
    r = await db.get("select status from returns where order_id=:o", o=oid)
    allowed = {
        "REQUESTED": ["APPROVED", "REJECTED"],
        "APPROVED": ["PICKED_UP"],
        "PICKED_UP": ["RECEIVED"],
    }
    require(action in allowed.get(r["status"], []), "Invalid return transition", 409)
    await db.run("update returns set status=:s where order_id=:o", o=oid, s=action)
    if action == "REJECTED":
        await transition(db, o, "DELIVERED")
    if action == "RECEIVED":
        await transition(db, o, "RETURNED")
        base = 0
        for i in await db.rows(
            "select r.variant,r.qty,i.price from return_items r join order_items i using(order_id,variant) where order_id=:o order by variant",
            o=oid,
        ):
            base += i["qty"] * i["price"]
            if not damaged:
                await move(db, i["variant"], i["qty"], 0, "Return", oid)
        amount = min(
            o["total"] - o["refunded"] - o["outstanding"],
            (o["total"] * base + o["subtotal"] // 2) // o["subtotal"],
        )
        if amount:
            await refund(db, o, amount, "return")
    return {"status": action}


async def expire(db: DB):
    rows = await db.rows(
        "select id from orders where status='PENDING_PAYMENT' and expires<=now() order by id limit 100 for update skip locked"
    )
    for row in rows:
        await release(db, await locked(db, row["id"]), "EXPIRED", "CANCELLED")
    return len(rows)


@router.post("/orders/{oid}/reorder")
async def reorder(oid: int, user: User, db: Database, cart: Cart):
    """Retry with fresh prices, stock checks and a new checkout key."""
    from .basket import put

    o = await db.get(
        "select status,uid from orders where id=:o and uid=:u", o=oid, u=user["id"]
    )
    require(
        o["status"] in ("EXPIRED", "CANCELLED", "RETURNED", "DELIVERED"),
        "Order still active",
        409,
    )
    require(not cart["pending_order"], "Finish or cancel pending payment first", 409)
    for line in await lines(db, oid):
        existing = await db.one(
            "select qty from cart_items where cart=:id and variant=:v",
            v=line["variant"],
            **cart,
        )
        if existing.get("qty", 0) < line["qty"]:
            await put(db, cart, line["variant"], line["qty"], not existing)
    return await quote(db, cart)
