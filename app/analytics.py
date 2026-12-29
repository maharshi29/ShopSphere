import csv
import io
from datetime import date

from fastapi import APIRouter, Response

from .core import DB, Admin, Database, Staff, cached, require

router = APIRouter(prefix="/admin", tags=["Operations"])


async def report(db: DB, start: date, end: date) -> dict:
    require(start <= end, "Invalid dates", 422)
    params = dict(start=start, end=end)
    base = """with sales as (select o.*,p.refunded,p.transaction_id is not null paid from orders o join payments p on p.order_id=o.id where o.created >= (cast(:start as date)::timestamp at time zone 'UTC') and o.created < ((cast(:end as date)+1)::timestamp at time zone 'UTC')),
    valid as (select *,total-refunded net from sales where paid and status not in ('CANCELLED','EXPIRED')) """
    result = await db.get(
        base
        + """select (select count(*) from users where role='customer') customers,
    (select count(*) from sales) orders,coalesce(sum(total),0) gross,coalesce(sum(refunded),0) refunds,coalesce(sum(net),0) net,coalesce(round(avg(net)),0) average,
    (select round(100*avg(paid::int),2) from sales) success_pct,
    (select round(100*avg((status='CANCELLED')::int),2) from sales) cancellation_pct from valid""",
        **params,
    )
    for unit in ("day", "month"):
        result[unit] = await db.rows(
            base
            + f"select date_trunc('{unit}',created at time zone 'UTC')::date period,sum(net) revenue from valid group by 1 order by 1",
            **params,
        )
    result["top"] = await db.rows(
        base
        + "select name,sum(qty) units from valid v join order_items i on v.id=i.order_id group by name order by units desc,name limit 10",
        **params,
    )
    result["categories"] = await db.rows(
        base
        + "select category,round(sum(net::numeric*i.price*i.qty/nullif(subtotal,0))) net from valid v join order_items i on i.order_id=v.id group by category",
        **params,
    )
    result["frequency"] = await db.rows(
        base
        + "select uid,count(*) purchases from valid group by uid order by purchases desc limit 100",
        **params,
    )
    result["low"] = await db.rows(
        "select id,sku,stock-reserved available from variants where stock-reserved<=5 order by available limit 100"
    )
    return result


@router.get("/analytics")
async def analytics(
    db: Database,
    user: Admin,
    start: date = date(2020, 1, 1),
    end: date = date(2099, 12, 31),
    export: bool = False,
):
    data = await cached(f"stats:{start}:{end}", lambda: report(db, start, end))
    if export:
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(["UTC day", "Net paise"])
        for day in data["day"]:
            writer.writerow([day["period"], day["revenue"]])
        return Response(stream.getvalue(), media_type="text/csv")
    return data


@router.get("/audit")
async def audit(db: Database, user: Admin):
    return await db.rows("select * from audit order by id desc limit 200")


@router.get("/jobs")
async def jobs(db: Database, user: Staff):
    return await db.rows(
        "select id,subject,attempts,due,sent from outbox order by id desc limit 100"
    )


@router.get("/reconciliation")
async def reconciliation(db: Database, user: Admin):
    return await db.rows(
        """select p.order_id,p.status,p.provider,o.status fulfillment,p.amount,p.refunded,p.extra_capture,p.receipt,p.reference from payments p join orders o on p.order_id=o.id where p.extra_capture is not null or (p.provider='razorpay' and (p.status in ('AUTHORIZED','PENDING') or (p.receipt is not null and p.reference is null))) or exists(select 1 from refunds r where r.order_id=o.id and r.status in ('REVIEW','QUEUED','PENDING','FAILED')) or (o.status in ('EXPIRED','CANCELLED') and p.transaction_id is not null and p.refunded<p.amount)"""
    )
