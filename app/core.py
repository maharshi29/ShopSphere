"""Shared transaction boundary, API dependencies and infrastructure."""

import base64
import hashlib
import json
import secrets
import time
from collections.abc import AsyncIterator
from typing import Annotated, Any

import jwt
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from .config import cfg

engine = create_async_engine(cfg.url, pool_pre_ping=True, hide_parameters=True)
cache = Redis.from_url(
    cfg.redis_url, decode_responses=True, socket_connect_timeout=1, socket_timeout=1
)
box = Fernet(
    base64.urlsafe_b64encode(hashlib.sha256(("mail:" + cfg.secret).encode()).digest())
)
hits = Counter("shop_cache", "Cache outcomes", ["outcome"])
outcomes = Counter("shop_events", "Business operations", ["kind", "outcome"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def require(ok: Any, msg: str = "Not found", status: int = 404) -> None:
    if not ok:
        raise HTTPException(status, msg)


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def token() -> str:
    return secrets.token_urlsafe(32)


def now() -> int:
    return int(time.time())


class DB:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn

    async def run(self, sql: str, **params):
        return await self.conn.execute(text(sql), params)

    async def rows(self, sql: str, **params) -> list[dict]:
        return [dict(x) for x in (await self.run(sql, **params)).mappings()]

    async def one(self, sql: str, **params) -> dict:
        row = (await self.run(sql, **params)).mappings().first()
        return dict(row) if row else {}

    async def get(self, sql: str, **params) -> dict:
        row = await self.one(sql, **params)
        require(row)
        return row

    async def audit(self, uid: int | None, action: str):
        await self.run(
            "insert into audit(uid,action) values(:uid,:action)", uid=uid, action=action
        )

    async def mail(self, uid: int, subject: str, body: str, dedup: str | None = None):
        await self.run(
            "insert into outbox(uid,subject,payload,dedup) values(:uid,:subject,:body,:dedup) on conflict(dedup) do nothing",
            dedup=dedup,
            uid=uid,
            subject=subject,
            body=box.encrypt(body.encode()).decode(),
        )


async def invalidate():
    try:
        await cache.set(f"shop:{cfg.pg_db}:epoch", token())
    except RedisError:
        hits.labels("offline").inc()


async def transaction(request: Request) -> AsyncIterator[DB]:
    async with engine.begin() as conn:
        db = DB(conn)
        yield db
        if request.method != "GET" and "/admin/" in request.url.path:
            await db.audit(request.state.uid, request.method + " " + request.url.path)
    path = request.url.path.removeprefix("/api/v1/")
    if request.method != "GET" and (
        path == "auth/register"
        or path.partition("/")[0]
        in {"admin", "products", "checkout", "payments", "orders"}
    ):
        await invalidate()


Database = Annotated[DB, Depends(transaction, scope="function")]


async def cached(key: str, fetch):
    if cfg.ttl <= 0:
        return await fetch()
    try:
        epoch = str(await cache.get(f"shop:{cfg.pg_db}:epoch") or "0")
        key = f"shop:{cfg.pg_db}:{epoch}:{digest(key)}"
        raw = await cache.get(key)
        if raw:
            hits.labels("hit").inc()
            return json.loads(raw)
    except RedisError:
        hits.labels("offline").inc()
        return await fetch()
    hits.labels("miss").inc()
    value = await fetch()
    try:
        await cache.setex(key, cfg.ttl, json.dumps(jsonable_encoder(value)))
    except RedisError:
        hits.labels("offline").inc()
    return value


async def limit(key: str, count: int = 10):
    try:
        key = "shop:limit:" + cfg.pg_db + ":" + digest(key) + str(now() // 60)
        pipe: Any = cache.pipeline()
        result = await pipe.incr(key).expire(key, 65).execute()
        require(result[0] <= count, "Try later", 429)
    except RedisError:
        raise HTTPException(503, "Rate limiter unavailable") from None


async def limit_client(request: Request, count: int = 30):
    host = request.client.host if request.client else "unknown"
    await limit(f"client:{request.url.path}:{host}", count)


def access(uid: int, sid: int) -> str:
    return jwt.encode(
        dict(
            sub=str(uid),
            sid=sid,
            iss="shopsphere",
            aud="store",
            purpose="access",
            iat=now(),
            exp=now() + 900,
        ),
        cfg.secret,
        algorithm="HS256",
    )


def decode(raw: str) -> dict:
    require(len(raw) <= 2048, "Invalid token", 401)
    try:
        data = jwt.decode(
            raw,
            cfg.secret,
            algorithms=["HS256"],
            audience="store",
            issuer="shopsphere",
            options={"require": ["exp", "iat", "sub", "sid", "purpose"]},
        )
        sub, sid = data["sub"], data["sid"]
        require(
            data["purpose"] == "access"
            and isinstance(sub, str)
            and 1 <= len(sub) <= 10
            and sub.isascii()
            and sub.isdecimal()
            and 0 < int(sub) <= 2147483647
            and type(sid) is int
            and 0 < sid <= 2147483647,
            "Invalid token",
            401,
        )
        return data
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        raise HTTPException(401, "Invalid or expired token") from None


async def optional(
    request: Request,
    db: Database,
    auth: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> dict:
    require(
        len(request.headers.getlist("authorization")) <= 1, "Invalid authorization", 401
    )
    if not auth:
        require("authorization" not in request.headers, "Invalid authorization", 401)
        return {}
    data = decode(auth.credentials)
    user = await db.one(
        """select u.id,u.email,u.name,u.role,u.verified,u.active,u.photo,u.preferences,s.id sid
    from users u join sessions s on s.uid=u.id where u.id=:uid and s.id=:sid and u.active and u.verified and not s.revoked and s.expires>now()""",
        uid=int(data["sub"]),
        sid=data["sid"],
    )
    require(user, "Session ended", 401)
    request.state.uid = user["id"]
    return user


OptionalUser = Annotated[dict, Depends(optional)]


async def current(user: OptionalUser) -> dict:
    require(user, "Login required", 401)
    return user


User = Annotated[dict, Depends(current)]


async def staff(user: User) -> dict:
    require(user["role"] in ("staff", "admin"), "Staff only", 403)
    return user


async def admin(user: User) -> dict:
    require(user["role"] == "admin", "Administrator only", 403)
    return user


Staff = Annotated[dict, Depends(staff)]
Admin = Annotated[dict, Depends(admin)]
