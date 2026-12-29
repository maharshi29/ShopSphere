from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Request
from pydantic import AwareDatetime, Field

from .config import cfg
from .core import (
    DB,
    Admin,
    Database,
    Input,
    OptionalUser,
    User,
    digest,
    limit_client,
    require,
    token,
)
from .responses import Quote

router = APIRouter(tags=["Shopping"])


class Quantity(Input):
    qty: int = Field(ge=1, le=99)


class Item(Quantity):
    variant: int


class Code(Input):
    code: str = Field(pattern="^[A-Z0-9-]{2,30}$")


class Coupon(Code):
    kind: Literal["fixed", "percent"]
    amount: int = Field(gt=0, le=1000000000)
    minimum: int = Field(0, ge=0)
    cap: int = Field(1000000000, ge=0)
    expires: AwareDatetime
    quota: int = Field(100, gt=0)
    per_user: int = Field(1, gt=0)
    product: int | None = None
    category: int | None = None
    first_only: bool = False


@router.post("/admin/coupons")
async def create_coupon(x: Coupon, user: Admin, db: Database):
    return await db.get(
        """insert into coupons(code,kind,amount,minimum,cap,expires,quota,per_user,product,category,first_only)
    values(:code,:kind,:amount,:minimum,:cap,:expires,:quota,:per_user,:product,:category,:first_only) returning *""",
        **x.model_dump(),
    )


@router.get("/admin/coupons")
async def coupons(user: Admin, db: Database):
    return await db.rows(
        "select c.*,count(r.order_id) used from coupons c left join redemptions r on r.code=c.code and not r.released group by c.code order by c.code"
    )


@router.patch("/admin/coupons/{code}")
async def toggle(code: str, active: bool, user: Admin, db: Database):
    return await db.get(
        "update coupons set active=:a where code=:c returning *", c=code, a=active
    )


@router.post("/cart/guest")
async def guest(db: Database, request: Request):
    await limit_client(request)
    raw = token()
    await db.run("insert into carts(guest) values(:g)", g=digest(raw))
    return {"guest": raw}


async def cart_for(
    db: Database, user: OptionalUser, x_guest: Annotated[str | None, Header()] = None
) -> dict:
    if user:
        await db.get("select id from users where id=:id for no key update", **user)
        await db.run(
            "insert into carts(uid) values(:id) on conflict do nothing", **user
        )
        return await db.get("select * from carts where uid=:id for update", **user)
    require(x_guest, "Login or create a guest cart", 401)
    return await db.get(
        "select * from carts where guest=:g for update", g=digest(x_guest or "")
    )


Cart = Annotated[dict, Depends(cart_for)]


def percent(value: int, bps: int) -> int:
    return (value * bps + 5000) // 10000


def totals(subtotal: int, discount: int, method: str) -> dict:
    net = subtotal - discount
    shipping = (
        cfg.express
        if method == "express"
        else (0 if net >= cfg.free_at else cfg.standard)
    )
    if not subtotal:
        shipping = 0
    tax = percent(net, cfg.tax_bps)
    return dict(
        subtotal=subtotal,
        discount=discount,
        tax=tax,
        shipping=shipping,
        total=net + tax + shipping,
    )


async def savings(db: DB, cart: dict, items: list, subtotal: int) -> int:
    if not cart["coupon"]:
        return 0
    c = await db.get("select * from coupons where code=:coupon for update", **cart)
    usage = await db.get(
        "select count(*) n,count(*) filter(where uid=:uid) mine from redemptions where code=:coupon and not released",
        **cart,
    )
    valid = (
        c["active"]
        and c["expires"] > datetime.now(UTC)
        and subtotal >= c["minimum"]
        and usage["n"] < c["quota"]
        and usage["mine"] < c["per_user"]
    )
    if c["first_only"] and await db.one(
        "select id from orders where uid=:uid and status not in ('CANCELLED','EXPIRED') limit 1",
        **cart,
    ):
        valid = False
    eligible = sum(
        i["qty"] * i["price"]
        for i in items
        if c["product"] in (None, i["product"])
        and c["category"] in (None, i["category"])
    )
    require(valid and eligible, "Coupon not applicable", 409)
    return min(
        eligible,
        c["cap"],
        c["amount"] if c["kind"] == "fixed" else percent(eligible, c["amount"] * 100),
    )


async def quote(
    db: DB, cart: dict, method: str = "standard", lock: bool = False
) -> dict:
    if cart["pending_order"]:
        require(not lock, "Finish or cancel pending payment first", 409)
        o = await db.get(
            "select id pending_order,subtotal,discount,tax,shipping,total from orders where id=:o and uid=:uid",
            o=cart["pending_order"],
            **cart,
        )
        return dict(
            **o,
            items=await db.rows(
                "select * from order_items where order_id=:o order by variant",
                o=cart["pending_order"],
            ),
            coupon=cart["coupon"],
        )
    rows = await db.rows(
        """select i.variant,i.qty,p.name,v.price,v.product,p.category,v.sku,p.archived,v.stock-v.reserved available from cart_items i join variants v on v.id=i.variant join products p on p.id=v.product where i.cart=:id order by i.variant"""
        + (" for update of v for share of p" if lock else ""),
        **cart,
    )
    if lock:
        require(
            rows
            and all(not i["archived"] and i["qty"] <= i["available"] for i in rows),
            "Empty cart or insufficient stock",
            409,
        )
    subtotal = sum(i["price"] * i["qty"] for i in rows)
    return dict(
        items=rows,
        coupon=cart["coupon"],
        **totals(subtotal, await savings(db, cart, rows, subtotal), method),
    )


@router.get("/cart", response_model=Quote)
async def view(
    db: Database, cart: Cart, method: Literal["standard", "express"] = "standard"
):
    return await quote(db, cart, method)


def editable(cart: dict):
    require(not cart["pending_order"], "Finish or cancel pending payment first", 409)


async def put(db: DB, cart: dict, vid: int, qty: int, add: bool):
    editable(cart)
    row = await db.get(
        "select stock-reserved available from variants v join products p on p.id=v.product where v.id=:v and not archived",
        v=vid,
    )
    old = await db.one(
        "select qty from cart_items where cart=:id and variant=:v", v=vid, **cart
    )
    if add:
        qty += old.get("qty", 0)
    else:
        require(old)
    require(qty <= min(99, row["available"]), "Insufficient stock", 409)
    return await db.get(
        "insert into cart_items values(:id,:v,:q) on conflict(cart,variant) do update set qty=excluded.qty returning *",
        q=qty,
        v=vid,
        **cart,
    )


@router.post("/cart/items")
async def add_item(x: Item, db: Database, cart: Cart):
    return await put(db, cart, x.variant, x.qty, True)


@router.patch("/cart/items/{vid}")
async def change_item(vid: int, x: Quantity, db: Database, cart: Cart):
    return await put(db, cart, vid, x.qty, False)


@router.delete("/cart/items/{vid}")
async def remove_item(vid: int, db: Database, cart: Cart):
    editable(cart)
    return await db.get(
        "delete from cart_items where cart=:id and variant=:v returning *",
        v=vid,
        **cart,
    )


@router.delete("/cart")
async def clear(db: Database, cart: Cart):
    editable(cart)
    await db.run("delete from cart_items where cart=:id", **cart)
    return await remove_coupon(db, cart)


@router.delete("/cart/coupon")
async def remove_coupon(db: Database, cart: Cart):
    editable(cart)
    return await db.get(
        "update carts set coupon=null where id=:id returning id", **cart
    )


@router.put("/cart/coupon")
async def apply(x: Code, db: Database, cart: Cart, user: User):
    editable(cart)
    require(
        await db.one("select code from coupons where code=:c", c=x.code),
        "Unknown coupon",
        400,
    )
    return await quote(
        db,
        await db.get(
            "update carts set coupon=:c where id=:id returning *", c=x.code, **cart
        ),
    )


@router.get("/wishlist")
async def wishlist(user: User, db: Database):
    return await db.rows(
        "select variant,p.id product,p.name,v.price,not archived and stock>reserved available from wishlist w join variants v on v.id=w.variant join products p on p.id=v.product where w.uid=:id",
        **user,
    )


@router.put("/wishlist/{vid}")
async def wish(vid: int, user: User, db: Database):
    await db.run(
        "insert into wishlist values(:id,:v) on conflict do nothing", v=vid, **user
    )
    return {"variant": vid}


@router.delete("/wishlist/{vid}")
async def unmark(vid: int, user: User, db: Database):
    return await db.get(
        "delete from wishlist where uid=:id and variant=:v returning variant",
        v=vid,
        **user,
    )


@router.post("/wishlist/{vid}/move")
async def transfer(vid: int, user: User, db: Database, cart: Cart):
    await unmark(vid, user, db)
    return await put(db, cart, vid, 1, True)


@router.get("/admin/coupons/{code}/history")
async def redemptions(code: str, user: Admin, db: Database, offset: int = 0):
    return await db.rows(
        "select * from redemptions where code=:c order by order_id desc limit 100 offset :start",
        c=code,
        start=max(offset, 0),
    )
