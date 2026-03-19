import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import Base, make_engine


@pytest.mark.asyncio
async def test_engine_creation():
    eng = make_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await eng.dispose()


@pytest.mark.asyncio
async def test_session_fixture(db_session: AsyncSession):
    assert db_session is not None
    assert isinstance(db_session, AsyncSession)
