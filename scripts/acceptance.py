"""Run against a disposable, seeded local stack with Mailpit and Beat."""

import os
import struct
import time
import zlib
from pathlib import Path
from uuid import uuid4

import httpx
from dotenv import dotenv_values


def png():
    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\0\x00\xaa\xbb"))
        + chunk(b"IEND", b"")
    )


def mail(email, subject):
    for _ in range(45):
        data = httpx.get(
            "http://127.0.0.1:8025/api/v1/messages", trust_env=False
        ).json()
        for m in data["messages"]:
            if m["To"][0]["Address"] == email and m["Subject"] == subject:
                return (
                    httpx.get(
                        "http://127.0.0.1:8025/api/v1/message/" + m["ID"],
                        trust_env=False,
                    )
                    .json()["Text"]
                    .strip()
                )
        time.sleep(1)
    raise AssertionError("Mailpit timeout " + subject)


def call(client, method, path, body=None, status=200, **kwargs):
    r = client.request(method, path, json=body, **kwargs)
    assert r.status_code == status, (path, r.status_code, r.text[:250])
    print(method, path, r.status_code, flush=True)
    return r.json() if "json" in r.headers["content-type"] else r.text


def login(client, credentials):
    client.headers["Authorization"] = (
        "Bearer " + call(client, "POST", "auth/login", credentials)["access_token"]
    )


def run():
    root = "http://127.0.0.1:8000/api/v1/"
    c = httpx.Client(base_url=root, trust_env=False)
    a = httpx.Client(base_url=root, trust_env=False)
    key = uuid4().hex
    creds = dict(email=f"demo{key}@example.com", password=uuid4().hex)
    call(c, "POST", "auth/register", dict(name="Sample Customer", **creds), 201)
    call(
        c,
        "POST",
        "auth/verify",
        dict(token=mail(creds["email"], "Verify your email").splitlines()[-1]),
    )
    login(c, creds)
    login(
        a,
        dict(
            email="admin@example.com",
            password=os.getenv("DEMO_PASSWORD")
            or dotenv_values(Path(".env"))["DEMO_PASSWORD"],
        ),
    )
    before = call(a, "GET", "admin/analytics")
    cat = call(a, "POST", "admin/categories", dict(name="Studio " + key))
    product = call(
        a,
        "POST",
        "admin/products",
        dict(
            name="Studio Monitor",
            slug=key,
            description="Studio speakers",
            brand=1,
            category=cat["id"],
        ),
    )
    path = f"admin/products/{product['id']}"
    call(
        a, "POST", path + "/images", files={"file": ("sample.png", png(), "image/png")}
    )
    v = call(
        a,
        "POST",
        path + "/variants",
        dict(sku=key, price=99000, original=119000, stock=4),
    )
    call(a, "POST", f"admin/inventory/{v['id']}", dict(delta=1, reason="Receipt"))
    coupon = dict(
        code=key[:10].upper(), amount=10, kind="percent", expires="2099-01-01T00:00:00Z"
    )
    call(a, "POST", "admin/coupons", coupon)
    call(c, "GET", "products")
    p = call(c, "GET", "products?q=laptop&minimum=100000&maximum=6000000")["items"][0]
    pid = p["id"]
    item = call(c, "GET", f"products/{pid}")["variants"][0]
    call(c, "PUT", f"wishlist/{item['id']}")
    for variant in (item, v):
        call(c, "POST", "cart/items", dict(variant=variant["id"], qty=1))
    call(c, "PUT", "cart/coupon", dict(code=coupon["code"]))
    addr = call(
        c,
        "POST",
        "addresses",
        dict(
            line="Sample Lane 7",
            city="Ahmedabad",
            state="Gujarat",
            pin="380015",
            phone="9000000000",
        ),
    )
    body = dict(address=addr["id"], method="express")
    headers = {"Idempotency-Key": key}
    result = call(c, "POST", "checkout", body, 201, headers=headers)
    assert call(c, "GET", "cart")["pending_order"] == result["id"]
    assert result == call(c, "POST", "checkout", body, 201, headers=headers)
    oid = result["id"]
    route = f"orders/{oid}"
    pay = f"payments/{oid}/simulate?outcome=CAPTURED"
    call(c, "POST", pay)
    assert call(c, "POST", pay)["duplicate"]
    captured = call(c, "GET", route)
    assert captured["payment"] == "CAPTURED" and captured["status"] == "CONFIRMED"
    assert call(c, "GET", "cart")["items"] == []
    assert call(a, "GET", f"admin/inventory/{v['id']}")["balance"]["stock"] == 4
    assert call(a, "GET", "admin/analytics")["net"] == before["net"] + result["total"]
    assert str(oid) in mail(creds["email"], "Order CONFIRMED")
    assert str(result["total"]) in call(c, "GET", route + "/invoice")
    assert call(c, "GET", "orders")[0]["id"] == oid
    for status in ("PROCESSING", "SHIPPED", "DELIVERED"):
        call(a, "POST", "admin/" + route + "/" + status)
    assert call(c, "GET", route)["shipment"]["tracking"]
    assert call(
        c, "PUT", f"products/{pid}/reviews", dict(rating=5, body="Good laptop")
    )["verified"]
    call(c, "POST", route + "/return", dict(reason="Wrong size"))
    for action in ("APPROVED", "PICKED_UP", "RECEIVED"):
        call(a, "POST", f"admin/returns/{oid}/{action}")
    final = call(c, "GET", route)
    assert (
        final["payment"] == "REFUNDED"
        and final["status"] == "RETURNED"
        and final["refunded"] == result["total"]
    )
    assert call(a, "GET", f"admin/inventory/{v['id']}")["balance"]["stock"] == 5
    assert call(a, "GET", "admin/analytics")["net"] == before["net"]
    assert call(a, "GET", "admin/audit")
    print("PASS", oid)


if __name__ == "__main__":
    run()
