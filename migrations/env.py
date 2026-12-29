import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import cfg


def migrate(conn):
    context.configure(connection=conn)
    with context.begin_transaction():
        context.run_migrations()


async def run():
    engine = create_async_engine(cfg.url)
    async with engine.connect() as conn:
        await conn.run_sync(migrate)
    await engine.dispose()


asyncio.run(run())
