"""Regenerate the offline API, Postman workflow and table relationship map."""

import json
import re
from pathlib import Path

from app.main import app


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + "\n", encoding="utf8")


spec = app.openapi()
save("docs/openapi.json", spec)
api = """# HTTP reference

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
"""
for path, methods in spec["paths"].items():
    for method, op in methods.items():
        api += f"| {method.upper()} | `{path}` | {op['summary']} | {op.get('tags', ['Health'])[0]} |\n"
Path("docs/API_REFERENCE.md").write_text(api)
steps = []


def step(title, method, path, body=None, script="", login=False, key=False):
    headers = [] if login else [{"key": "Authorization", "value": "Bearer {{token}}"}]
    if key:
        headers.append({"key": "Idempotency-Key", "value": "{{$guid}}"})
    request = dict(method=method, url="{{base}}/" + path, header=headers)
    if body:
        headers.append({"key": "Content-Type", "value": "application/json"})
        request["body"] = {"mode": "raw", "raw": json.dumps(body)}
    steps.append(
        dict(
            name=title,
            request=request,
            event=[
                dict(
                    listen="test",
                    script=dict(
                        type="text/javascript",
                        exec=[
                            "pm.test('Successful',()=>pm.expect(pm.response.code).to.be.within(200,299));",
                            script,
                        ],
                    ),
                )
            ],
        )
    )


for email in ("buyer1", "admin"):
    if email == "admin":
        step(
            "Sign in as admin",
            "POST",
            "auth/login",
            {"email": "admin@example.com", "password": "{{password}}"},
            "pm.environment.set('token',pm.response.json().access_token);",
            True,
        )
        for status in ["PROCESSING", "SHIPPED", "DELIVERED"]:
            step(status, "POST", "admin/orders/{{order}}/" + status)
        step("Sales", "GET", "admin/analytics")
        continue
    step(
        "Customer login",
        "POST",
        "auth/login",
        {"email": "buyer1@example.com", "password": "{{password}}"},
        "pm.environment.set('token',pm.response.json().access_token);",
        True,
    )
    step("Search", "GET", "products?q=laptop")
    step(
        "Address",
        "GET",
        "addresses",
        script="pm.environment.set('address',pm.response.json()[0].id);",
    )
    step("Save", "PUT", "wishlist/5")
    step("Move", "POST", "wishlist/5/move")
    step("Quote", "GET", "cart")
    step(
        "Reserve",
        "POST",
        "checkout",
        {"address": "{{address}}"},
        "pm.environment.set('order',pm.response.json().id);",
        key=True,
    )
    step("Capture", "POST", "payments/{{order}}/simulate?outcome=CAPTURED")
    step("Check status", "GET", "orders/{{order}}")
    step("Invoice", "GET", "orders/{{order}}/invoice")
step(
    "Customer login again",
    "POST",
    "auth/login",
    {"email": "buyer1@example.com", "password": "{{password}}"},
    "pm.environment.set('token',pm.response.json().access_token);",
    True,
)
step("Review", "PUT", "products/3/reviews", dict(rating=5, body="Excellent purchase"))
step(
    "Request return",
    "POST",
    "orders/{{order}}/return",
    dict(reason="Demonstration return"),
)
step(
    "Admin login again",
    "POST",
    "auth/login",
    {"email": "admin@example.com", "password": "{{password}}"},
    "pm.environment.set('token',pm.response.json().access_token);",
    True,
)
for s in ("APPROVED", "PICKED_UP", "RECEIVED"):
    step(s, "POST", "admin/returns/{{order}}/" + s)
step(
    "Refund",
    "GET",
    "orders/{{order}}",
    script="pm.test('Refunded',()=>pm.expect(pm.response.json().payment).to.equal('REFUNDED'));",
)
save(
    "postman/ShopSphere.postman_collection.json",
    dict(
        info=dict(
            name="ShopSphere seeded journey",
            schema="https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        ),
        item=steps,
    ),
)
save(
    "postman/Local.postman_environment.json",
    dict(
        name="ShopSphere local",
        values=[
            dict(
                key=k,
                value=v,
                enabled=True,
                type="secret" if k in ("password", "token") else "default",
            )
            for k, v in dict(
                base="http://127.0.0.1:8000/api/v1",
                password="",
                token="",
                address="",
                order="",
            ).items()
        ],
    ),
)
schema = Path("migrations/versions/initial.sql").read_text()
erd = "erDiagram\n"
tables = re.findall(r"CREATE TABLE (\w+)\((.*?)\);", schema, re.S)
for name, body in tables:
    # Include the additive columns introduced in revision 002.
    additions = {
        "carts": ", pending_order int UNIQUE REFERENCES orders",
        "payments": ", checked_at timestamptz, receipt text UNIQUE, extra_capture text",
        "refunds": ", provider_id text UNIQUE, checked_at timestamptz",
        "outbox": ", dedup text UNIQUE",
    }
    body += additions.get(name, "")
    erd += "    " + name + " {\n"
    for field, kind in re.findall(
        r"(?:^|,)\s*(\w+) (serial|text|int|boolean|jsonb|bigint|timestamptz|date|tsvector)\b",
        body,
    ):
        erd += f"        {kind} {field}\n"
    erd += "    }\n"
    for link in re.finditer(r"(?:^|,)\s*(\w+) [^,]*?REFERENCES (\w+)", body):
        field, parent = link.groups()
        cardinality = (
            "o|" if "PRIMARY KEY" in link.group() or "UNIQUE" in link.group() else "o{"
        )
        left = (
            "|o"
            if (name, field)
            in [
                ("categories", "parent"),
                ("carts", "pending_order"),
                ("carts", "uid"),
                ("movements", "order_id"),
                ("coupons", "category"),
                ("coupons", "product"),
                ("audit", "uid"),
            ]
            else "||"
        )
        erd += f"    {parent} {left}--{cardinality} {name} : {field}\n"
erd += "    order_items ||--o| return_items : purchased_line\n"
Path("docs/ER.md").write_text(
    "# ShopSphere relations\n\n```mermaid\n"
    + erd
    + "```\n\nSee revisions 001 and 002 for keys, indexes, defaults and constraints. The return line must match the purchased order and variant pair.\n"
)
print(len(tables), sum(len(v) for v in spec["paths"].values()))
