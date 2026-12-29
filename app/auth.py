import asyncio
import json
from typing import Annotated, Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Request
from pydantic import EmailStr, Field

from .core import (
    DB,
    Admin,
    Database,
    Input,
    User,
    access,
    digest,
    limit,
    limit_client,
    require,
    token,
)
from .responses import PublicProfile, SessionPair

router = APIRouter(tags=["Identity"])
hasher = PasswordHasher()
# Give unknown accounts the same password verification work as a wrong password.
_dummy_hash = hasher.hash(token())
Password = Annotated[str, Field(min_length=10, max_length=128, repr=False)]
Name = Annotated[str, Field(min_length=2, max_length=90)]


class Email(Input):
    email: EmailStr


class Credentials(Email):
    password: Password


class Register(Credentials):
    name: Name


class Code(Input):
    token: str = Field(min_length=1, max_length=128, repr=False)


class Reset(Code):
    password: Password


class Change(Input):
    password: Password
    old: Password


class Profile(Input):
    name: Name
    preferences: dict[str, bool] | None = None


class Address(Input):
    line: str = Field(min_length=5, max_length=160)
    city: Name
    state: Name
    pin: str = Field(pattern=r"^[1-9]\d{5}$")
    phone: str = Field(pattern=r"^[6-9]\d{9}$")
    shipping: bool = True
    billing: bool = True


class Role(Input):
    role: Literal["customer", "staff", "admin"]
    active: bool


async def matches(encoded: str, raw: str) -> bool:
    try:
        return await asyncio.to_thread(hasher.verify, encoded, raw)
    except VerifyMismatchError:
        return False


async def issue(db: DB, uid: int, purpose: str):
    raw = token()
    await db.run("delete from tokens where uid=:u and purpose=:p", u=uid, p=purpose)
    await db.run(
        "insert into tokens values(:d,:u,:p,now()+interval '30 minutes')",
        d=digest(raw),
        u=uid,
        p=purpose,
    )
    await db.mail(
        uid,
        "Verify your email" if purpose == "verify" else "Reset your password",
        f"Your single-use code expires in 30 minutes.\n{raw}",
    )


async def consume(db: DB, raw: str, purpose: str) -> int:
    await db.one(
        "select id from users where id=(select uid from tokens where digest=:d and purpose=:p) for update",
        d=digest(raw),
        p=purpose,
    )
    row = await db.one(
        "delete from tokens where digest=:d and purpose=:p and expires>now() returning uid",
        d=digest(raw),
        p=purpose,
    )
    require(row, "Invalid or expired code", 400)
    return row["uid"]


@router.post("/auth/register", status_code=201)
async def register(x: Register, db: Database, request: Request):
    await limit_client(request)
    u = await db.get(
        "insert into users(email,name,password) values(:e,:n,:p) returning id",
        e=x.email.lower(),
        n=x.name,
        p=await asyncio.to_thread(hasher.hash, x.password),
    )
    await issue(db, u["id"], "verify")
    return u


@router.post("/auth/verify")
async def verify(x: Code, db: Database, request: Request):
    await limit_client(request)
    uid = await consume(db, x.token, "verify")
    result = await db.get(
        "update users set verified=true where id=:u returning verified", u=uid
    )
    await db.mail(
        uid,
        "Registration confirmed",
        "Your ShopSphere email is verified. You can now sign in.",
    )
    return result


@router.post("/auth/forgot")
async def forgot(x: Email, db: Database, request: Request):
    await limit_client(request)
    await limit("forgot" + x.email.lower(), 3)
    u = await db.one(
        "select id from users where email=:e and active for update", e=x.email.lower()
    )
    if u:
        await issue(db, u["id"], "reset")
    return {"accepted": True}


async def revoke(db: DB, uid: int):
    await db.run("update sessions set revoked=true where uid=:u and not revoked", u=uid)


async def replace(db: DB, uid: int, password: str):
    await db.run(
        "update users set password=:p where id=:u",
        p=await asyncio.to_thread(hasher.hash, password),
        u=uid,
    )
    await db.run("delete from tokens where uid=:u and purpose='reset'", u=uid)
    await revoke(db, uid)
    return {"changed": True}


@router.post("/auth/reset")
async def reset(x: Reset, db: Database, request: Request):
    await limit_client(request)
    return await replace(db, await consume(db, x.token, "reset"), x.password)


@router.post("/auth/change")
async def change(x: Change, db: Database, user: User):
    await limit(f"change:{user['id']}")
    u = await db.get("select password from users where id=:u for update", u=user["id"])
    require(await matches(u["password"], x.old), "Invalid password", 403)
    return await replace(db, user["id"], x.password)


async def session(db: DB, uid: int, sid: int | None = None):
    raw = token()
    if sid is None:
        sid = (
            await db.get(
                "insert into sessions(uid,digest,expires) values(:u,:d,now()+interval '30 days') returning id",
                u=uid,
                d=digest(raw),
            )
        )["id"]
    else:
        await db.run("update sessions set digest=:d where id=:s", d=digest(raw), s=sid)
    return dict(
        access_token=access(uid, int(sid)), refresh_token=raw, token_type="bearer"
    )


@router.post("/auth/login", response_model=SessionPair)
async def login(x: Credentials, db: Database, request: Request):
    await limit("login" + x.email.lower())
    await limit_client(request, 120)
    u = await db.one(
        "select * from users where email=:e for no key update", e=x.email.lower()
    )
    valid = await matches(u.get("password", _dummy_hash), x.password)
    if not u or not valid:
        await db.audit(u.get("id"), "login failed")
        await db.conn.commit()
        require(False, "Invalid credentials", 401)
    require(u["active"] and u["verified"], "Verify email or contact support", 403)
    await db.audit(u["id"], "login")
    guest = request.headers.get("X-Guest")
    if guest:
        cart = await db.one(
            "select id from carts where guest=:g for update", g=digest(guest)
        )
        if cart:
            own = await db.get(
                "insert into carts(uid) values(:u) on conflict(uid) do update set uid=excluded.uid returning id",
                u=u["id"],
            )
            await db.run(
                """insert into cart_items select :c,variant,qty from cart_items where cart=:g
            on conflict(cart,variant) do update set qty=least(99,cart_items.qty+excluded.qty)""",
                c=own["id"],
                g=cart["id"],
            )
            await db.run("delete from carts where id=:id", **cart)
    return await session(db, u["id"])


@router.post("/auth/refresh", response_model=SessionPair)
async def refresh(x: Code, db: Database, request: Request):
    await limit_client(request, 120)
    s = await db.one(
        """select s.id,s.uid from sessions s join users u on u.id=s.uid where digest=:d and not revoked and expires>now() and active and verified for update of s""",
        d=digest(x.token),
    )
    require(s, "Invalid refresh token", 401)
    return await session(db, s["uid"], s["id"])


@router.post("/auth/logout")
async def logout(db: Database, user: User):
    return await db.get(
        "update sessions set revoked=true where id=:sid returning revoked", **user
    )


@router.post("/auth/logout-all")
async def logout_all(db: Database, user: User):
    await revoke(db, user["id"])
    return {"revoked": True}


@router.get("/users/me", response_model=PublicProfile)
async def profile(user: User):
    return user


@router.patch("/users/me")
async def update(x: Profile, user: User, db: Database):
    return await db.get(
        "update users set name=:n,preferences=coalesce(cast(:p as jsonb),preferences) where id=:id returning name,preferences",
        n=x.name,
        p=json.dumps(x.preferences) if x.preferences is not None else None,
        **user,
    )


@router.get("/users/sessions")
async def sessions(db: Database, user: User):
    return await db.rows(
        "select id,created,expires,revoked from sessions where uid=:id order by id desc limit 100",
        **user,
    )


@router.delete("/users/me")
async def deactivate(user: User, db: Database):
    require(user["role"] == "customer", "Contact admin", 403)
    await db.run("update users set active=false where id=:id", **user)
    await db.run("delete from tokens where uid=:id", **user)
    return await logout_all(db, user)


@router.get("/admin/users")
async def customers(db: Database, user: Admin, offset: int = 0):
    return await db.rows(
        "select id,name,email,role,active,verified from users order by id desc limit 100 offset :n",
        n=max(offset, 0),
    )


@router.patch("/admin/users/{uid}")
async def edit_user(uid: int, x: Role, db: Database, user: Admin):
    require(uid != user["id"], "Cannot change own role", 403)
    await db.run("select pg_advisory_xact_lock(7362)")
    require(
        await db.one(
            "select id from users where id=:id and active and role='admin' for update",
            **user,
        ),
        "Administrator only",
        403,
    )
    result = await db.get(
        "update users set role=:role,active=:active where id=:uid returning id,role,active",
        uid=uid,
        **x.model_dump(),
    )
    await revoke(db, uid)
    await db.run("delete from tokens where uid=:u and purpose='reset'", u=uid)
    return result


@router.get("/addresses")
async def addresses(db: Database, user: User):
    return await db.rows(
        "select * from addresses where uid=:id order by shipping desc,id", **user
    )


@router.post("/addresses")
@router.put("/addresses/{aid}")
async def save_address(x: Address, db: Database, user: User, aid: int | None = None):
    fields = dict(uid=user["id"], aid=aid, **x.model_dump())
    await db.get("select id from users where id=:uid for update", **fields)
    await db.run(
        "update addresses set billing=billing and not :billing,shipping=shipping and not :shipping where uid=:uid",
        **fields,
    )
    sql = (
        "insert into addresses(uid,line,city,state,pin,phone,shipping,billing) values(:uid,:line,:city,:state,:pin,:phone,:shipping,:billing)"
        if aid is None
        else "update addresses set (line,city,state,pin,phone,shipping,billing)=(:line,:city,:state,:pin,:phone,:shipping,:billing) where id=:aid and uid=:uid"
    )
    return await db.get(sql + " returning *", **fields)


@router.delete("/addresses/{aid}")
async def remove_address(aid: int, db: Database, user: User):
    return await db.get(
        "delete from addresses where id=:aid and uid=:id returning id", aid=aid, **user
    )


@router.delete("/users/sessions/{sid}")
async def end_session(sid: int, db: Database, user: User):
    return await db.get(
        "update sessions set revoked=true where id=:s and uid=:u returning id,revoked",
        s=sid,
        u=user["id"],
    )
