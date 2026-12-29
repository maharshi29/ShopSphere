"""Beat polls durable outbox rows. Redis contains task names only."""

import asyncio
import html
import json
import re
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from celery import Celery
from cryptography.fernet import InvalidToken
from fastapi import HTTPException

from .analytics import report
from .config import cfg
from .core import DB, box, cache, digest, engine, invalidate, require
from .orders import credit, expire, invoice, locked, settle
from .providers import RazorpaySandboxProvider, sandbox_ready

celery = Celery("shop", broker=cfg.redis_url)
celery.conf.update(
    task_time_limit=cfg.task_seconds,
    task_soft_time_limit=cfg.task_seconds - 10,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        name: dict(task="shop." + name, schedule=seconds)
        for name, seconds in [
            ("dispatch", 4),
            ("maintenance", 30),
            ("summary", 86400),
            ("reconcile", 300),
        ]
    },
)


def send(row: dict):
    body = box.decrypt(row["payload"].encode()).decode()
    msg = EmailMessage()
    msg["Subject"] = row["subject"]
    msg["From"] = cfg.sender
    msg["To"] = row["email"]
    msg["Message-ID"] = f"<shop-{row['id']}@shopsphere.example>"
    msg.set_content(body)
    msg.add_alternative(
        f'<main style="font:16px Arial;color:#103d34"><h2>ShopSphere</h2><h3>{html.escape(row["subject"])}</h3><p style="white-space:pre-wrap">{html.escape(body)}</p></main>',
        subtype="html",
    )
    with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=6) as smtp:
        if cfg.smtp_user or cfg.mode == "production":
            smtp.starttls(context=ssl.create_default_context())
        if cfg.smtp_user:
            smtp.login(cfg.smtp_user, cfg.smtp_password)
        smtp.send_message(msg)


async def dispatch():
    if not cfg.smtp_host:
        return 0
    for n in range(15):
        async with engine.begin() as conn:
            db = DB(conn)
            row = await db.one(
                """select b.*,u.email from outbox b join users u on u.id=b.uid where sent is null and due<=now() and attempts<6 order by b.id limit 1 for update of b skip locked"""
            )
            if not row:
                return n
            try:
                await asyncio.to_thread(send, row)
            except (OSError, smtplib.SMTPException, InvalidToken, ValueError) as exc:
                print(
                    json.dumps(
                        dict(job="mail", id=row["id"], failure=type(exc).__name__)
                    )
                )
                await db.run(
                    "update outbox set attempts=attempts+1,due=now()+interval '10 seconds'*power(2,attempts) where id=:id",
                    **row,
                )
            else:
                await db.run(
                    "update outbox set sent=now(),payload='' where id=:id", **row
                )
    return 15


async def maintenance():
    async with engine.begin() as conn:
        db = DB(conn)
        count = await expire(db)
        await db.run("delete from tokens where expires<now()")
        for row in await db.rows(
            "select order_id from payments where transaction_id is not null and status in ('CAPTURED','PARTIALLY_REFUNDED','REFUNDED') and exists(select 1 from timeline where timeline.order_id=payments.order_id and status='CONFIRMED') and not exists(select 1 from invoices where invoices.order_id=payments.order_id) limit 20"
        ):
            await invoice(db, await locked(db, row["order_id"]))
    if count:
        await invalidate()
    return count


async def summary():
    async with engine.begin() as conn:
        db = DB(conn)
        day = datetime.now(UTC).date() - timedelta(days=1)
        data = await report(db, day, day)
        for u in await db.rows("select id from users where role='admin' and active"):
            await db.mail(
                u["id"],
                "Daily sales",
                f"{day} UTC. Orders {data['orders']}, net paise {data['net']}",
                dedup=f"sales-{day}-{u['id']}",
            )


async def check_payment(provider: RazorpaySandboxProvider, row: dict):
    oid = row["order_id"]
    ref = row["reference"]
    if not ref:
        matches = await provider.request("orders?receipt=" + row["receipt"])
        items = matches["items"]
        if len(items) != 1:
            return
        ref = provider.reference(items[0], row["amount"], row["receipt"])
        async with engine.begin() as conn:
            db = DB(conn)
            o = await locked(db, oid)
            require(o["reference"] in (None, ref), "Reference mismatch", 409)
            await db.run(
                "update payments set reference=:r where order_id=:o", o=oid, r=ref
            )
    data = await provider.request(f"orders/{ref}/payments")
    for payment in data["items"]:
        if payment["status"] != "captured" or payment["order_id"] != ref:
            continue
        txn = payment["id"]
        require(
            re.fullmatch(r"[A-Za-z0-9_-]{1,100}", txn)
            and type(payment["amount"]) is int,
            "Invalid payment",
            502,
        )
        async with engine.begin() as conn:
            db = DB(conn)
            await settle(
                db,
                await locked(db, oid),
                "sync:" + txn,
                "CAPTURED",
                txn,
                payment["amount"],
                payment["currency"],
            )
        await invalidate()


async def check_refund(provider: RazorpaySandboxProvider, row: dict):
    txn = row["transaction_id"]
    key = digest(f"refund-{txn}-{row['id']}")[:32]
    rid = row["provider_id"]
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,100}", txn), "Invalid transaction", 502)
    result = (
        await provider.request(f"payments/{txn}/refunds/{rid}")
        if rid
        else await provider.refund(txn, row["amount"], key)
    )
    require(
        result["payment_id"] == txn
        and type(result["amount"]) is int
        and result["amount"] == row["amount"]
        and result["currency"] == "INR"
        and result["receipt"] == key
        and re.fullmatch(r"rfnd_[A-Za-z0-9]+", result["id"])
        and (not rid or rid == result["id"]),
        "Refund mismatch",
        502,
    )
    status = {"processed": "PROCESSED", "pending": "PENDING", "failed": "FAILED"}[
        result["status"]
    ]
    async with engine.begin() as conn:
        db = DB(conn)
        o = await locked(db, row["order_id"])
        changed = await db.one(
            """update refunds set provider_id=:r,status=:s where id=:i and status in ('QUEUED','PENDING') and (provider_id is null or provider_id=:r) returning amount""",
            r=result["id"],
            s=status,
            i=row["id"],
        )
        if changed and status == "PROCESSED":
            await credit(db, o, changed["amount"])
    await invalidate()


async def reconcile():
    if not sandbox_ready():
        return
    provider = RazorpaySandboxProvider()
    async with engine.begin() as conn:
        db = DB(conn)
        payments = await db.rows("""update payments set checked_at=now() where order_id in
            (select order_id from payments where provider='razorpay' and transaction_id is null
            and (reference is not null or receipt is not null)
            and (checked_at is null or checked_at<now()-interval '2 minutes')
            order by checked_at nulls first,order_id limit 10 for update skip locked)
            returning order_id,reference,receipt,amount""")
        refunds = await db.rows("""update refunds r set checked_at=now() from payments p
            where p.order_id=r.order_id and p.provider='razorpay' and r.id in
            (select id from refunds where status in ('QUEUED','PENDING')
            and (checked_at is null or checked_at<now()-interval '2 minutes')
            order by checked_at nulls first,id limit 10 for update skip locked)
            returning r.*,p.transaction_id""")
    # One invalid provider record must not starve the remaining batch.
    slots = asyncio.Semaphore(4)

    async def process(job, row):
        async with slots:
            try:
                await job(provider, row)
            except (HTTPException, KeyError, TypeError, ValueError) as exc:
                print(
                    json.dumps(
                        dict(
                            job=job.__name__,
                            order=row["order_id"],
                            failure=type(exc).__name__,
                        )
                    )
                )

    await asyncio.gather(
        *(process(check_refund, r) for r in refunds),
        *(process(check_payment, p) for p in payments),
    )


async def execute(job):
    try:
        result = await job()
        print(json.dumps(dict(job=job.__name__, result=result)))
        return result
    finally:
        await engine.dispose()
        await cache.aclose()


def register(job):
    @celery.task(
        name="shop." + job.__name__,
        autoretry_for=(Exception,),
        retry_backoff=True,
        max_retries=3,
    )
    def task():
        return asyncio.run(execute(job))


for job in (maintenance, dispatch, summary, reconcile):
    register(job)
