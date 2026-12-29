import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import HTTPException

from app.basket import percent, totals
from app.config import cfg
from app.core import DB, access, box, cache, decode, engine
from app.providers import signed
from app.worker import dispatch, maintenance
from scripts.acceptance import png


def key():
    return uuid.uuid4().hex


async def sql(query, **params):
    async with engine.begin() as conn:
        return await DB(conn).one(query, **params)


async def req(c, method, path, data=None, status=200, h=None, **kw):
    r = await c.request(method, path, headers=h, json=data, **kw)
    assert r.status_code == status, (path, r.text[:300])
    return r.json() if "json" in r.headers["content-type"] else r.content


async def auth(c, email="admin", password=None):
    res = await req(
        c,
        "POST",
        "auth/login",
        dict(email=email + "@example.com", password=password or cfg.demo_password),
    )
    return {"Authorization": "Bearer " + res["access_token"]}


async def buyer(c, i):
    h = await auth(c, f"buyer{i}")
    addr = (await req(c, "GET", "addresses", h=h))[0]["id"]
    return {**h, "Idempotency-Key": key()}, dict(address=addr)


async def prepare(c, i, vid):
    h, x = await buyer(c, i)
    await req(c, "DELETE", "cart", h=h)
    await req(c, "POST", "cart/items", dict(variant=vid, qty=1), h=h)
    return h, x


async def checkout(c, i, vid):
    h, x = await prepare(c, i, vid)
    return h, (await req(c, "POST", "checkout", x, 201, h))["id"]


@pytest.mark.parametrize(
    "value,bps,expected",
    [(1, 5000, 1), (99, 500, 5), (10, 0, 0), (99999999, 10000, 99999999)],
)
def test_round(value, bps, expected):
    assert percent(value, bps) == expected


def test_shipping():
    assert totals(0, 0, "standard")["total"] == 0
    assert totals(cfg.free_at, 0, "standard")["shipping"] == 0
    assert totals(500, 0, "express")["shipping"] == cfg.express


@pytest.mark.parametrize(
    "field,value",
    [
        ("exp", 0),
        ("aud", "other"),
        ("purpose", "reset"),
        ("iss", "other"),
        ("sub", "not-an-id"),
        ("sub", "2147483648"),
        ("sid", True),
        ("sid", -1),
    ],
)
def test_claims(field, value):
    data = jwt.decode(access(1, 2), cfg.secret, algorithms=["HS256"], audience="store")
    data[field] = value
    with pytest.raises(HTTPException):
        decode(jwt.encode(data, cfg.secret, algorithm="HS256"))


async def test_health(client):
    for path in ("ready", "live"):
        assert (await client.get("http://test/health/" + path)).status_code == 200
    assert (await client.get("http://test/metrics")).status_code == 403
    assert (
        b"shop_requests"
        in (
            await client.get(
                "http://test/metrics",
                headers={"Authorization": "Bearer " + cfg.metrics_token},
            )
        ).content
    )
    assert (await sql("select count(*) n from orders where request_key like 'seed-%'"))[
        "n"
    ] == 500


async def test_identity(client):
    c = client
    creds = dict(email=key() + "@example.com", password=key())
    data = dict(**creds, name="Sample")
    await req(c, "POST", "auth/register", dict(**data, role="admin"), 422)
    uid = (await req(c, "POST", "auth/register", data, 201))["id"]
    await req(c, "POST", "auth/register", data, 409)
    await req(c, "POST", "auth/login", creds, 403)

    async def code():
        row = await sql(
            "select payload from outbox where uid=:u order by id desc limit 1", u=uid
        )
        return dict(
            token=box.decrypt(row["payload"].encode()).decode().splitlines()[-1]
        )

    verify = await code()
    await req(c, "POST", "auth/verify", verify)
    await req(c, "POST", "auth/verify", verify, 400)
    await req(c, "POST", "auth/login", {**creds, "password": key()}, 401)
    session = await req(c, "POST", "auth/login", creds)
    refresh = dict(token=session["refresh_token"])
    new = await req(c, "POST", "auth/refresh", refresh)
    await req(c, "POST", "auth/refresh", refresh, 401)
    h = {"Authorization": "Bearer " + new["access_token"]}
    await req(c, "PATCH", "users/me", dict(name="New name"), h=h)
    assert await req(c, "GET", "users/sessions", h=h)
    await req(c, "POST", "users/photo", h=h, files={"file": ("x.png", png())})
    await req(c, "POST", "auth/forgot", dict(email=creds["email"]))
    await req(c, "POST", "auth/reset", dict(**await code(), password=creds["password"]))
    await req(c, "GET", "users/me", status=401, h=h)
    h = await auth(c, creds["email"].split("@")[0], creds["password"])
    await req(
        c,
        "POST",
        "auth/change",
        dict(old=creds["password"], password=cfg.demo_password),
        h=h,
    )
    h = await auth(c, creds["email"].split("@")[0])
    await req(c, "POST", "auth/logout", h=h)
    await req(c, "GET", "users/me", status=401, h=h)
    h = await auth(c, creds["email"].split("@")[0])
    await req(c, "POST", "auth/forgot", dict(email=creds["email"]))
    pending = await code()
    await req(c, "DELETE", "users/me", h=h)
    await req(c, "GET", "users/me", status=401, h=h)
    await req(c, "POST", "auth/reset", dict(**pending, password=key()), 400)


async def test_guest_and_profile(client):
    c = client
    g = {"X-Guest": (await req(c, "POST", "cart/guest"))["guest"]}
    await req(c, "POST", "cart/items", dict(variant=7, qty=1), h=g)
    res = await req(
        c,
        "POST",
        "auth/login",
        dict(email="buyer12@example.com", password=cfg.demo_password),
        h=g,
    )
    h = {"Authorization": "Bearer " + res["access_token"]}
    assert len((await req(c, "GET", "cart", h=h))["items"]) == 1
    await req(c, "GET", "cart", status=404, h=g)
    await req(c, "PATCH", "cart/items/7", {"qty": 2}, h=h)
    await req(c, "DELETE", "cart/items/7", h=h)
    await req(c, "PUT", "wishlist/3", h=h)
    assert await req(c, "GET", "wishlist", h=h)
    await req(c, "POST", "wishlist/3/move", h=h)
    await req(c, "POST", "cart/items", dict(variant=9, qty=-1), 422, h)
    await req(c, "POST", "cart/items", dict(variant=9, qty=99), 409, h)
    address = dict(
        line="Plot 101", city="Surat", state="Gujarat", pin="395001", phone="9111111111"
    )
    aid = (await req(c, "POST", "addresses", address, h=h))["id"]
    await req(c, "PUT", f"addresses/{aid}", address, h=h)
    await req(c, "DELETE", f"addresses/{aid}", h=h)
    await req(c, "GET", "admin/users", status=403, h=h)


async def test_catalogue(client):
    c = client
    a = await auth(c)
    cat = await req(c, "POST", "admin/categories", dict(name="Travel"), h=a)
    b = await req(c, "POST", "admin/brands", dict(name="Synthetic"), h=a)
    assert await req(c, "GET", "brands")
    assert await req(c, "GET", "categories")
    x = dict(
        name="Test Bag",
        slug="test-bag",
        brand=b["id"],
        category=cat["id"],
        description="Travel bag",
        featured=True,
    )
    pid = (await req(c, "POST", "admin/products", x, h=a))["id"]
    path = f"admin/products/{pid}"
    await req(c, "PUT", path, x, h=a)
    vid = (
        await req(
            c,
            "POST",
            path + "/variants",
            dict(sku="TEST", stock=7, price=200, original=300),
            h=a,
        )
    )["id"]
    img = await req(c, "POST", path + "/images", h=a, files={"file": ("a.png", png())})
    assert (await c.get("http://test" + img["path"])).content == png()
    await req(
        c,
        "POST",
        path + "/images",
        status=422,
        h=a,
        files={"file": ("bad.png", b"bad")},
    )
    assert (
        await req(
            c,
            "GET",
            f"products?q=bag&category={cat['id']}&brand={b['id']}&available=true&featured=true",
        )
    )["items"]
    await req(c, "GET", f"products/{pid}")
    await req(c, "GET", f"products/{pid}")
    await req(c, "PATCH", f"admin/variants/{vid}", dict(price=150, original=250), h=a)
    assert (await req(c, "GET", f"products/{pid}"))["price"] == 150
    await req(c, "POST", f"admin/inventory/{vid}", dict(delta=-2, reason="Defect"), h=a)
    assert (await req(c, "GET", f"admin/inventory/{vid}", h=a))["balance"][
        "ledger_stock"
    ] == 5
    await req(c, "DELETE", path, h=a)
    await req(c, "GET", f"products/{pid}", status=404)
    assert (await c.get("http://test" + img["path"])).status_code == 404


async def test_operations(client):
    c = client
    a = await auth(c)
    h, oid = await checkout(c, 21, 77)
    path = f"orders/{oid}"
    await req(c, "GET", path, status=404, h=await auth(c, "buyer22"))
    await req(c, "POST", "admin/" + path + "/DELIVERED", status=409, h=a)
    await req(c, "POST", f"payments/{oid}/initiate", h=h)
    await req(c, "POST", f"payments/{oid}/simulate?outcome=AUTHORIZED", h=h)
    pay = f"payments/{oid}/simulate?outcome=CAPTURED"
    responses = await asyncio.gather(*[req(c, "POST", pay, h=h) for _ in range(3)])
    assert sum(bool(x.get("duplicate")) for x in responses) == 2
    assert b"INVOICE" in await req(c, "GET", path + "/invoice", h=h)
    for s in ("PROCESSING", "SHIPPED", "DELIVERED"):
        await req(c, "POST", "admin/" + path + "/" + s, h=a)
    order = await req(c, "GET", path, h=h)
    assert order["shipment"]["status"] == "DELIVERED"
    review = "products/39/reviews"
    r = await req(c, "PUT", review, dict(body="Great", rating=5), h=h)
    assert r["verified"]
    await req(c, "PATCH", f"admin/reviews/{r['id']}?visible=false", h=a)
    assert not (await req(c, "GET", review))["items"] or all(
        i["id"] != r["id"] for i in (await req(c, "GET", review))["items"]
    )
    await req(c, "DELETE", review, h=h)
    await req(
        c,
        "POST",
        path + "/return",
        dict(reason="Too large", items=[dict(variant=77, qty=2)]),
        409,
        h,
    )
    await req(c, "POST", path + "/return", dict(reason="Changed mind"), h=h)
    for s in ("APPROVED", "PICKED_UP", "RECEIVED"):
        await req(c, "POST", f"admin/returns/{oid}/{s}", h=a)
    assert (await req(c, "GET", path, h=h))["payment"] == "REFUNDED"
    for endpoint in (
        "orders",
        "users",
        "audit",
        "analytics",
        "analytics?export=true",
        "jobs",
        "reconciliation",
        "coupons",
    ):
        await req(c, "GET", "admin/" + endpoint, h=a)
    await req(c, "GET", "orders", h=h)
    await req(c, "PATCH", "admin/users/98", dict(role="staff", active=True), h=a)
    await req(c, "PATCH", "admin/users/104", dict(role="staff", active=True), 403, a)


async def test_reservation_race(client):
    c = client
    a = await auth(c)
    vid = 51
    stock = (await sql("select stock from variants where id=51"))["stock"]
    await req(
        c,
        "POST",
        "admin/inventory/51",
        dict(delta=1 - stock, reason="Test last unit"),
        h=a,
    )
    people = [await prepare(c, i, vid) for i in (31, 32)]
    rs = await asyncio.gather(
        *[c.post("checkout", json=x, headers=h) for h, x in people]
    )
    assert sorted(r.status_code for r in rs) == [201, 409]
    h, x = people[0 if rs[0].status_code == 201 else 1]
    oid = (await req(c, "POST", "checkout", x, 201, h))["id"]
    await req(c, "POST", "checkout", dict(**x, method="express"), 409, h)
    await req(c, "POST", f"payments/{oid}/simulate?outcome=FAILED", h=h)
    assert await sql("select id from variants where id=51 and reserved=0 and stock=1")
    await asyncio.gather(
        *[
            req(c, "POST", "admin/inventory/51", dict(delta=1, reason="Delivery"), h=a)
            for _ in range(4)
        ]
    )
    assert await sql("select id from variants where id=51 and stock=5")


async def test_coupon_race(client):
    c = client
    a = await auth(c)
    people = [await prepare(c, i, i) for i in (41, 42)]
    for name, d in (("OLD", -1), ("LAST", 1)):
        x = dict(
            code=name,
            kind="fixed",
            amount=500,
            expires=(datetime.now(UTC) + timedelta(days=d)).isoformat(),
            quota=1,
        )
        await req(c, "POST", "admin/coupons", x, h=a)
    for h, _body in people:
        for code, status in (("INVALID", 400), ("OLD", 409), ("LAST", 200)):
            await req(c, "PUT", "cart/coupon", dict(code=code), status, h)
    rs = await asyncio.gather(
        *[c.post("checkout", json=x, headers=h) for h, x in people]
    )
    assert sorted(r.status_code for r in rs) == [201, 409]
    await req(c, "PATCH", "admin/coupons/LAST?active=false", h=a)


async def test_expired_late_capture(client):
    h, oid = await checkout(client, 50, 78)
    await sql("update orders set expires=now() where id=:o returning id", o=oid)
    assert await maintenance() == 1
    assert await maintenance() == 0
    await req(client, "POST", f"payments/{oid}/simulate?outcome=CAPTURED", h=h)
    o = await req(client, "GET", f"orders/{oid}", h=h)
    assert (o["status"], o["payment"]) == ("EXPIRED", "REFUNDED")


async def test_refund_race(client):
    c = client
    h, x = await prepare(c, 51, 89)
    orders = await asyncio.gather(
        *[req(c, "POST", "checkout", x, 201, h) for _ in range(4)]
    )
    assert len({i["id"] for i in orders}) == 1
    oid = orders[0]["id"]
    await req(c, "POST", f"payments/{oid}/simulate?outcome=CAPTURED", h=h)
    a = await auth(c)
    path = f"admin/refunds/{oid}"
    amount = orders[0]["total"]
    await req(
        c, "POST", path, dict(amount=amount + 1), 409, {**a, "Idempotency-Key": key()}
    )
    rs = await asyncio.gather(
        *[
            c.post(
                path,
                json=dict(amount=amount - 1),
                headers={**a, "Idempotency-Key": key()},
            )
            for _ in range(2)
        ]
    )
    assert sorted(r.status_code for r in rs) == [200, 409]
    await req(c, "POST", f"orders/{oid}/cancel", h=h)
    assert (await req(c, "GET", f"orders/{oid}", h=h))["refunded"] == amount


async def test_webhook(client, monkeypatch):
    monkeypatch.setattr(cfg, "webhook_secret", key())
    h, oid = await checkout(client, 52, 81)
    p = await sql(
        "update payments set provider='razorpay' where order_id=:o returning reference,amount",
        o=oid,
    )
    data = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": dict(
                    status="captured",
                    amount=p["amount"],
                    currency="INR",
                    id="sandbox_test",
                    order_id=p["reference"],
                )
            }
        },
    }
    raw = json.dumps(data).encode()
    for signature, status in [("bad", 401), (signed(raw, cfg.webhook_secret), 200)]:
        r = await client.post(
            "payments/webhooks/razorpay",
            content=raw,
            headers={"X-Razorpay-Signature": signature},
        )
        assert r.status_code == status
    assert (await req(client, "GET", f"orders/{oid}", h=h))["payment"] == "CAPTURED"


async def test_outage(client, monkeypatch):
    from redis.exceptions import RedisError

    async def offline(*a, **kw):
        raise RedisError()

    monkeypatch.setattr(cache, "get", offline)
    assert (await req(client, "GET", "products"))["items"]
    monkeypatch.setattr(cfg, "smtp_host", "localhost")

    def fail(row):
        raise OSError()

    monkeypatch.setattr("app.worker.send", fail)
    async with engine.begin() as conn:
        await DB(conn).mail(1, "Test", "Test")
    await dispatch()
    assert await sql("select id from outbox where attempts>0 and sent is null")


async def test_job_idempotency(client, monkeypatch):
    from app.worker import summary

    monkeypatch.setattr(cfg, "smtp_host", "test")
    sent = []
    monkeypatch.setattr("app.worker.send", lambda row: sent.append(row["id"]))
    await summary()
    while await dispatch():
        pass
    assert sent and len(set(sent)) == len(sent)
    assert await dispatch() == 0


async def test_rate_limit(client):
    for i in range(4):
        await req(
            client,
            "POST",
            "auth/forgot",
            dict(email="missing@example.com"),
            200 if i < 3 else 429,
        )


async def test_repeat_purchase_and_taxonomy(client):
    c = client
    h, oid = await checkout(c, 71, 87)
    await req(c, "POST", f"orders/{oid}/cancel", h=h)
    assert (await req(c, "POST", f"orders/{oid}/reorder", h=h))["items"][0][
        "variant"
    ] == 87
    a = await auth(c)
    await req(c, "PATCH", "admin/categories/2", dict(name="Smartphones", parent=1), h=a)
    await req(
        c, "PATCH", "admin/categories/1", dict(name="Electronics", parent=2), 409, a
    )
    await req(c, "GET", "admin/coupons/SAVE1/history", h=a)
    session = (await req(c, "GET", "users/sessions", h=h))[0]
    await req(c, "DELETE", f"users/sessions/{session['id']}", h=h)
    await req(c, "GET", "users/me", status=401, h=h)


async def test_pending_cart_and_failed_payment(client):
    h, x = await prepare(client, 61, 120)
    await req(client, "PUT", "cart/coupon", dict(code="SAVE1"), h=h)
    first = await req(client, "POST", "checkout", x, 201, h)
    oid = first["id"]
    bag = await req(client, "GET", "cart", h=h)
    assert bag["pending_order"] == oid and bag["total"] == first["total"]
    h["Idempotency-Key"] = key()
    await req(client, "POST", "checkout", x, 409, h)
    await req(client, "DELETE", "cart", status=409, h=h)
    await req(client, "POST", f"payments/{oid}/simulate?outcome=FAILED", h=h)
    bag = await req(client, "GET", "cart", h=h)
    assert not bag["pending_order"] and bag["items"][0]["qty"] == 1
    await req(client, "POST", f"orders/{oid}/reorder", h=h)
    order = await req(client, "POST", "checkout", x, 201, h)
    assert (await req(client, "GET", "cart", h=h))["items"][0]["qty"] == 1
    await req(client, "POST", f"payments/{order['id']}/simulate?outcome=CAPTURED", h=h)
    assert not (await req(client, "GET", "cart", h=h))["items"]


async def test_staff_permissions_and_full_refund(client):
    h, oid = await checkout(client, 62, 121)
    staff = await auth(client, "staff1")
    for path in ("audit", "users", "analytics", "coupons", "reconciliation"):
        await req(client, "GET", "admin/" + path, status=403, h=staff)
    await req(
        client, "POST", f"payments/{oid}/simulate?outcome=CAPTURED", status=404, h=staff
    )
    await req(client, "POST", f"payments/{oid}/simulate?outcome=CAPTURED", h=h)
    total = (await req(client, "GET", f"orders/{oid}", h=h))["total"]
    path = f"admin/refunds/{oid}"
    await req(
        client,
        "POST",
        path,
        dict(amount=total),
        403,
        {**staff, "Idempotency-Key": key()},
    )
    a = {**await auth(client), "Idempotency-Key": key()}
    first = await req(client, "POST", path, dict(amount=total), h=a)
    assert await req(client, "POST", path, dict(amount=total), h=a) == first
    await req(client, "POST", f"admin/orders/{oid}/PROCESSING", status=409, h=staff)
    await req(client, "POST", f"orders/{oid}/cancel", h=h)
    assert (await req(client, "GET", f"orders/{oid}", h=h))["refunded"] == total


async def test_profile_pagination_and_logout(client):
    h = await auth(client, "buyer63")
    profile = await req(client, "GET", "users/me", h=h)
    assert profile["email"] == "buyer63@example.com" and "password" not in profile
    await req(
        client,
        "PATCH",
        "users/me",
        dict(name="Name", preferences={"alerts": True}),
        h=h,
    )
    assert (await req(client, "PATCH", "users/me", dict(name="Different"), h=h))[
        "preferences"
    ] == {"alerts": True}
    await req(client, "PUT", "wishlist/3", h=h)
    await req(client, "DELETE", "wishlist/3", h=h)
    await req(client, "POST", "auth/logout-all", h=h)
    await req(client, "GET", "users/me", status=401, h=h)
    assert (await req(client, "GET", "products?page=9999"))["meta"]["total"] >= 200
    await req(client, "GET", "products/999999999999999999999999", status=422)


async def test_signed_events(client, monkeypatch):
    monkeypatch.setattr(cfg, "webhook_secret", key())
    h, oid = await checkout(client, 64, 122)
    p = await sql(
        "update payments set provider='razorpay' where order_id=:o returning reference,amount",
        o=oid,
    )

    async def send(raw, status=200):
        r = await client.post(
            "payments/webhooks/razorpay",
            content=raw,
            headers={"X-Razorpay-Signature": signed(raw, cfg.webhook_secret)},
        )
        assert r.status_code == status
        return r.json()

    for raw in (b"{", b"[]", b'{"event":"payment.captured"}'):
        await send(raw, 400)

    def event(txn="pay_A", amount=p["amount"], state="captured"):
        return json.dumps(
            {
                "event": "payment." + state,
                "payload": {
                    "payment": {
                        "entity": dict(
                            status=state,
                            order_id=p["reference"],
                            id=txn,
                            amount=amount,
                            currency="INR",
                        )
                    }
                },
            }
        ).encode()

    await send(event(amount=1), 400)
    await send(event(amount=float(p["amount"])), 400)
    assert (await send(event()))["status"] == "CONFIRMED"
    assert (await send(event()))["duplicate"]
    assert (await send(event(state="failed")))["duplicate"]
    assert (await send(event("pay_B")))["review"]
    assert await sql(
        "select order_id from payments where order_id=:o and extra_capture='pay_B' and status='CAPTURED'",
        o=oid,
    )


async def test_gateway_recovery_and_refund(client, monkeypatch):
    from app.providers import RazorpaySandboxProvider
    from app.worker import reconcile

    h, x = await prepare(client, 65, 123)
    x["provider"] = "razorpay"
    monkeypatch.setattr(cfg, "razor_key", "rzp_test_local")
    monkeypatch.setattr(cfg, "razor_secret", "")
    await req(client, "POST", "checkout", x, 503, h)
    monkeypatch.setattr(cfg, "razor_secret", key())
    monkeypatch.setattr(cfg, "webhook_secret", key())
    order = await req(client, "POST", "checkout", x, 201, h)
    oid = order["id"]
    keys = []

    async def gateway(self, path, body=None, key=None):
        if path == "orders":
            raise HTTPException(502, "Timeout")
        if path.startswith("orders?receipt="):
            return dict(
                items=[
                    dict(
                        receipt=path.split("=")[1],
                        currency="INR",
                        amount=order["total"],
                        id="order_demo",
                    )
                ]
            )
        if path == "orders/order_demo/payments":
            return dict(
                items=[
                    dict(
                        order_id="order_demo",
                        id="pay_demo",
                        status="captured",
                        currency="INR",
                        amount=order["total"],
                    )
                ]
            )
        if path == "payments/pay_demo/refund":
            keys.append(key)
            if len(keys) == 1:
                raise HTTPException(502, "Timeout")
            assert key == body["receipt"] == keys[0]
        else:
            assert path == "payments/pay_demo/refunds/rfnd_demo"
        return dict(
            payment_id="pay_demo",
            id="rfnd_demo",
            receipt=keys[0],
            status="pending" if body else "processed",
            currency="INR",
            amount=order["total"],
        )

    monkeypatch.setattr(RazorpaySandboxProvider, "request", gateway)
    await req(client, "POST", f"payments/{oid}/initiate", status=502, h=h)
    await req(client, "POST", f"payments/{oid}/initiate", status=409, h=h)
    await sql(
        "update payments set checked_at=null where order_id=:o returning order_id",
        o=oid,
    )
    await reconcile()
    path = f"orders/{oid}"
    assert (await req(client, "GET", path, h=h))["payment"] == "CAPTURED"
    await req(client, "POST", path + "/cancel", h=h)
    for state in ("QUEUED", "PENDING", "PROCESSED", "PROCESSED"):
        await sql(
            "update refunds set checked_at=null where order_id=:o returning id", o=oid
        )
        await reconcile()
        result = await req(client, "GET", path, h=h)
        assert result["refunds"][0]["status"] == state
        assert result["refunded"] == (order["total"] if state == "PROCESSED" else 0)
    assert len(keys) == 2


async def test_daily_deduplication(client):
    from app.worker import summary

    await asyncio.gather(summary(), summary())
    assert (
        await sql(
            "select count(*) n from outbox where subject='Daily sales' and uid=104"
        )
    )["n"] == 1


async def test_coupon_removal_and_production_guards(client, monkeypatch):
    h, x = await prepare(client, 66, 125)
    await req(client, "PUT", "cart/coupon", dict(code="SAVE2"), h=h)
    await req(client, "DELETE", "cart/coupon", h=h)
    assert (await req(client, "GET", "cart", h=h))["discount"] == 0
    order = await req(client, "POST", "checkout", x, 201, h)
    oid = order["id"]
    monkeypatch.setattr(cfg, "mode", "production")
    await req(
        client, "POST", f"payments/{oid}/simulate?outcome=CAPTURED", status=404, h=h
    )
    await req(client, "POST", f"payments/{oid}/initiate", status=503, h=h)
    await req(client, "POST", "checkout", x, 503, {**h, "Idempotency-Key": key()})
    await req(client, "POST", f"orders/{oid}/cancel", h=h)


async def test_gateway_transport(monkeypatch):
    import httpx

    from app.providers import RazorpaySandboxProvider

    monkeypatch.setattr(cfg, "razor_key", "rzp_test_fixtures")
    monkeypatch.setattr(cfg, "razor_secret", key())
    monkeypatch.setattr(cfg, "webhook_secret", key())

    async def receive(request):
        if request.url.path == "/v1/orders":
            data = json.loads(request.content)
            return httpx.Response(200, json={**data, "id": "order_123"})
        if request.url.path == "/v1/payments/pay_A/refund":
            assert (
                request.headers["X-Refund-Idempotency"]
                == json.loads(request.content)["receipt"]
            )
            return httpx.Response(200, json={"id": "rfnd_1"})
        raise httpx.ReadTimeout("timeout")

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: original(
            transport=httpx.MockTransport(receive), trust_env=False, **kw
        ),
    )
    provider = RazorpaySandboxProvider()
    assert await provider.create(1, 5000) == "order_123"
    assert (await provider.refund("pay_A", 5000, key()))["id"] == "rfnd_1"
    with pytest.raises(HTTPException) as e:
        await provider.request("orders/order_123/payments")
    assert e.value.status_code == 502


async def test_partial_damaged_return(client):
    h, x = await prepare(client, 67, 126)
    await req(client, "PATCH", "cart/items/126", dict(qty=2), h=h)
    order = await req(client, "POST", "checkout", x, 201, h)
    oid = order["id"]
    await req(client, "POST", f"payments/{oid}/simulate?outcome=CAPTURED", h=h)
    staff = await auth(client, "staff2")
    for status in ("PROCESSING", "SHIPPED", "DELIVERED"):
        await req(client, "POST", f"admin/orders/{oid}/{status}", h=staff)
    stock = await sql("select stock from variants where id=126")
    await req(
        client,
        "POST",
        f"orders/{oid}/return",
        dict(reason="Damaged", items=[dict(variant=126, qty=1)]),
        h=h,
    )
    for status in ("APPROVED", "PICKED_UP", "RECEIVED"):
        await req(client, "POST", f"admin/returns/{oid}/{status}?damaged=true", h=staff)
    await req(client, "POST", f"admin/returns/{oid}/RECEIVED", status=409, h=staff)
    result = await req(client, "GET", f"orders/{oid}", h=h)
    assert (
        result["payment"] == "PARTIALLY_REFUNDED"
        and result["refunded"] == (order["total"] + 1) // 2
    )
    assert await sql("select stock from variants where id=126") == stock
