"""Catalogue projections, inventory ledger and reviews."""

import json
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import Field

from .auth import Name
from .core import DB, Database, Input, Staff, User, cached, require
from .responses import Page

router = APIRouter(tags=["Catalogue"])


class Category(Input):
    name: Name
    parent: int | None = None


class Product(Input):
    name: Name
    slug: str = Field(pattern="^[a-z0-9-]{2,100}$")
    description: str = Field(max_length=4000)
    category: int
    brand: int
    featured: bool = False


class Price(Input):
    price: int = Field(gt=0, le=1000000000)
    original: int = Field(gt=0, le=1000000000)


class Variant(Price):
    sku: Name
    attributes: dict[str, str] = {}
    stock: int = Field(0, ge=0, le=1000000)


class Adjustment(Input):
    delta: int = Field(ge=-1000000, le=1000000)
    reason: Name


class Review(Input):
    rating: int = Field(ge=1, le=5)
    body: str = Field(min_length=2, max_length=1500)


@router.get("/categories")
async def categories(db: Database):
    return await cached(
        "categories", lambda: db.rows("select * from categories order by id")
    )


@router.get("/brands")
async def brands(db: Database):
    return await db.rows("select * from brands order by id")


@router.post("/admin/categories")
async def category(x: Category, user: Staff, db: Database):
    return await db.get(
        "insert into categories(name,parent) values(:name,:parent) returning *",
        **x.model_dump(),
    )


@router.post("/admin/brands")
async def brand(x: Category, user: Staff, db: Database):
    return await db.get(
        "insert into brands(name) values(:name) returning *", **x.model_dump()
    )


@router.post("/admin/products")
@router.put("/admin/products/{pid}")
async def product(x: Product, user: Staff, db: Database, pid: int | None = None):
    columns = "(name,slug,description,category,brand,featured)"
    values = "(:name,:slug,:description,:category,:brand,:featured)"
    sql = (
        f"insert into products{columns} values{values}"
        if pid is None
        else f"update products set {columns}={values},updated=now() where id=:pid"
    )
    return await db.get(sql + " returning id", pid=pid, **x.model_dump())


@router.delete("/admin/products/{pid}")
async def archive(pid: int, user: Staff, db: Database):
    return await db.get(
        "update products set archived=true,updated=now() where id=:pid returning id",
        pid=pid,
    )


async def move(
    db: DB, vid: int, delta: int, held: int, reason: str, oid: int | None = None
) -> dict:
    params = dict(v=vid, d=delta, h=held, r=reason, o=oid)
    row = await db.one(
        """update variants set stock=stock+:d,reserved=reserved+:h where id=:v and stock+:d>=reserved+:h and reserved+:h>=0 returning id,stock,reserved""",
        **params,
    )
    require(row, "Insufficient stock", 409)
    await db.run(
        "insert into movements(variant,order_id,delta,held,reason) values(:v,:o,:d,:h,:r)",
        **params,
    )
    if (
        row["stock"] - row["reserved"]
        <= 5
        < row["stock"] - delta - row["reserved"] + held
    ):
        for manager in await db.rows(
            "select id from users where role='admin' and active"
        ):
            await db.mail(manager["id"], "Low stock", f"Check variant {vid}")
    return row


@router.post("/admin/products/{pid}/variants")
async def variant(pid: int, x: Variant, user: Staff, db: Database):
    v = await db.get(
        """insert into variants(product,sku,attributes,price,original) values(:pid,:sku,cast(:a as jsonb),:price,:original) returning id""",
        pid=pid,
        a=json.dumps(x.attributes),
        **x.model_dump(),
    )
    await db.run(
        "insert into prices(variant,price) values(:id,:price)", **v, price=x.price
    )
    return await move(db, v["id"], x.stock, 0, "Initial stock")


@router.patch("/admin/variants/{vid}")
async def price(vid: int, x: Price, user: Staff, db: Database):
    old = await db.get("select price from variants where id=:v for update", v=vid)
    await db.run(
        "update variants set price=:price,original=:original where id=:v",
        v=vid,
        **x.model_dump(),
    )
    if old["price"] > x.price:
        for u in await db.rows("select uid from wishlist where variant=:v", v=vid):
            await db.mail(
                u["uid"],
                "Wishlist price drop",
                f"Variant {vid} now costs {x.price} paise.",
            )
    return await db.get(
        "insert into prices(variant,price) values(:v,:p) returning *", v=vid, p=x.price
    )


@router.post("/admin/inventory/{vid}")
async def adjust(vid: int, x: Adjustment, user: Staff, db: Database):
    return await move(db, vid, x.delta, 0, x.reason)


@router.get("/admin/inventory/{vid}")
async def ledger(vid: int, user: Staff, db: Database):
    return dict(
        balance=await db.get(
            """select stock,reserved,sum(delta) ledger_stock,sum(held) ledger_reserved from variants v join movements m on m.variant=v.id where v.id=:v group by v.id""",
            v=vid,
        ),
        movements=await db.rows(
            "select * from movements where variant=:v order by id desc limit 100", v=vid
        ),
        prices=await db.rows(
            "select * from prices where variant=:v order by id desc", v=vid
        ),
    )


projection = """select p.id,p.name,p.slug,p.description,p.category,p.brand,b.name brand_name,p.featured,p.created,p.updated,'INR' currency,
coalesce(r.rating,0) rating,(select path from images where product=p.id order by id desc limit 1) image,
min(v.price) price,jsonb_agg(jsonb_build_object('id',v.id,'sku',v.sku,'price',v.price,'original',v.original,'attributes',v.attributes,'available',v.stock-v.reserved) order by v.price,v.id) variants
from products p join variants v on v.product=p.id join brands b on b.id=p.brand
left join (select product,round(avg(rating),2) rating from reviews where visible group by product) r on r.product=p.id
where not p.archived """
grouping = " group by p.id,b.name,r.rating "


@router.get("/products", response_model=Page)
async def products(
    db: Database,
    q: str = Query("", max_length=120),
    category: int | None = None,
    brand: int | None = None,
    minimum: int = 0,
    maximum: int = 1000000000,
    rating: int = 0,
    available: bool = False,
    featured: bool = False,
    sort: Literal["new", "price", "rating", "high"] = "new",
    page: int = Query(1, ge=1),
    size: int = Query(12, ge=1, le=100),
):
    filters = (
        "and v.price between :minimum and :maximum and coalesce(r.rating,0)>=:rating "
    )
    if category is not None:
        filters += "and p.category=:category "
    if brand is not None:
        filters += "and p.brand=:brand "
    if q:
        filters += "and (p.search @@ websearch_to_tsquery('english',:q) or p.name ilike '%' || :q || '%') "
    if available:
        filters += "and v.stock>v.reserved "
    if featured:
        filters += "and p.featured "
    order = {
        "new": "id desc",
        "price": "price,id",
        "high": "price desc,id",
        "rating": "rating desc,id",
    }[sort]
    params = dict(
        minimum=minimum,
        maximum=maximum,
        rating=rating,
        category=category,
        brand=brand,
        q=q,
        n=size,
        start=(page - 1) * size,
    )

    async def fetch():
        rows = await db.rows(
            "select t.*,count(*) over() matches from ("
            + projection
            + filters
            + grouping
            + ") t order by "
            + order
            + " limit :n offset :start",
            **params,
        )
        total = rows[0]["matches"] if rows else 0
        if not rows and page > 1:
            total = (
                await db.get(
                    "select count(*) n from ("
                    + projection
                    + filters
                    + grouping
                    + ") t",
                    **params,
                )
            )["n"]
        return dict(
            items=rows,
            meta=dict(page=page, size=size, total=total),
        )

    return await cached(filters + order + str(params), fetch)


@router.get("/products/{pid}")
async def detail(pid: int, db: Database):
    async def fetch():
        p = await db.get(projection + "and p.id=:pid" + grouping, pid=pid)
        p["related"] = await db.rows(
            "select id,name from products p where category=:category and id<>:id and not archived and exists(select 1 from variants where product=p.id) order by id limit 4",
            **p,
        )
        p["images"] = await db.rows(
            "select path from images where product=:pid", pid=pid
        )
        return p

    return await cached(f"detail:{pid}", fetch)


@router.get("/products/{pid}/reviews")
async def reviews(pid: int, db: Database, page: int = Query(1, ge=1)):
    return dict(
        items=await db.rows(
            "select id,rating,body,verified from reviews where product=:pid and visible order by id desc limit 20 offset :start",
            pid=pid,
            start=(page - 1) * 20,
        ),
        distribution=await db.rows(
            "select rating,count(*) n from reviews where product=:pid and visible group by rating",
            pid=pid,
        ),
    )


@router.put("/products/{pid}/reviews")
async def review(pid: int, x: Review, user: User, db: Database):
    await db.get("select id from products where id=:p and not archived", p=pid)
    return await db.get(
        """insert into reviews(product,uid,rating,body,verified) values(:p,:u,:rating,:body,
    exists(select 1 from orders o join order_items i on o.id=i.order_id where i.product=:p and o.uid=:u and delivered is not null))
    on conflict(product,uid) do update set body=excluded.body,rating=excluded.rating,verified=excluded.verified returning *""",
        p=pid,
        u=user["id"],
        **x.model_dump(),
    )


@router.delete("/products/{pid}/reviews")
async def delete_review(pid: int, user: User, db: Database):
    return await db.get(
        "delete from reviews where uid=:u and product=:p returning id",
        u=user["id"],
        p=pid,
    )


@router.patch("/admin/reviews/{rid}")
async def moderate(rid: int, visible: bool, user: Staff, db: Database):
    return await db.get(
        "update reviews set visible=:v where id=:r returning id,visible",
        r=rid,
        v=visible,
    )


@router.patch("/admin/categories/{cid}")
async def rename_category(cid: int, user: Staff, db: Database, x: Category):
    await db.run("select pg_advisory_xact_lock(7361)")
    if x.parent is not None:
        cycle = await db.one(
            """with recursive chain as (
        select id,parent from categories where id=:parent union
        select c.id,c.parent from categories c join chain t on c.id=t.parent)
        select id from chain where id=:cid""",
            parent=x.parent,
            cid=cid,
        )
        require(not cycle, "Category cycle", 409)
    return await db.get(
        "update categories set name=:name,parent=:parent where id=:cid returning *",
        cid=cid,
        **x.model_dump(),
    )
