from collections.abc import AsyncGenerator

import structlog
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from parallax.config import settings

log = structlog.get_logger(__name__)


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str | None = None):
    from sqlalchemy import event

    url = database_url or settings.database_url
    is_sqlite = url.startswith("sqlite")

    kwargs: dict = {"echo": False, "future": True}
    if is_sqlite:
        # SQLite: serialise concurrent writers, enable WAL for better concurrency
        kwargs["connect_args"] = {"timeout": 30, "check_same_thread": False}
        kwargs["pool_size"] = 1
        kwargs["max_overflow"] = 0

    eng = create_async_engine(url, **kwargs)

    if is_sqlite:
        @event.listens_for(eng.sync_engine, "connect")
        def _set_wal(dbapi_conn, _record):
            dbapi_conn.execute("PRAGMA journal_mode=WAL")
            dbapi_conn.execute("PRAGMA busy_timeout=30000")

    return eng


engine = make_engine()

AsyncSessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
