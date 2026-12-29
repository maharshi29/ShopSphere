"""Create a fresh database per test session, never truncate an existing one."""

import asyncio
import os
import subprocess
import uuid

import asyncpg
import httpx
import pytest

from app.config import cfg

original = cfg.pg_db
name = "test_shop_" + uuid.uuid4().hex
cfg.pg_db = name
cfg.mode = "test"
cfg.allowed_hosts = ["test", "localhost", "127.0.0.1", "api"]
cfg.redis_url = cfg.redis_url.rsplit("/", 1)[0] + "/14"
cfg.smtp_host = ""
cfg.storage_url = ""
cfg.razor_key = cfg.razor_secret = cfg.webhook_secret = ""
os.environ.update(PG_DB=name, MODE="test")


async def manage(create):
    conn = await asyncpg.connect(
        user=cfg.pg_user,
        password=cfg.postgres_password,
        host=cfg.pg_host,
        port=cfg.pg_port,
        database=original,
    )
    await conn.execute(("create database " if create else "drop database ") + name)
    await conn.close()


@pytest.fixture(scope="session", autouse=True)
def database():
    from app.core import cache, engine
    from app.seed import seed

    async def prepare():
        await seed()
        await seed()
        await engine.dispose()
        await cache.aclose()

    asyncio.run(manage(True))
    try:
        subprocess.run(["alembic", "upgrade", "head"], check=True)
        asyncio.run(prepare())
        yield
    finally:
        asyncio.run(manage(False))


@pytest.fixture
async def client(tmp_path, monkeypatch):
    from app.core import cache, engine
    from app.main import app

    monkeypatch.chdir(tmp_path)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
    ) as c:
        yield c
    await engine.dispose()
    await cache.aclose()
