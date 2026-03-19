"""Tests for /api/v1/sources endpoints."""
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.main import app
from parallax.models import CollectionRun, SourceHealth


@pytest_asyncio.fixture
async def test_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


async def _add_health(db, source="hackernews", status="healthy", failures=0, avg_ms=120.0):
    now = datetime.now(timezone.utc)
    h = SourceHealth(
        source=source, status=status, consecutive_failures=failures,
        avg_response_ms=avg_ms, checked_at=now, last_success=now,
    )
    db.add(h)
    await db.flush()
    return h


async def _add_run(db, source="hackernews", status="success", signals=10):
    now = datetime.now(timezone.utc)
    r = CollectionRun(source=source, status=status, signals_collected=signals,
                      started_at=now, completed_at=now)
    db.add(r)
    await db.flush()
    return r


# ── GET /api/v1/sources ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_sources_empty(test_client):
    resp = await test_client.get("/api/v1/sources")
    assert resp.status_code == 200
    assert resp.json() == {}


@pytest.mark.asyncio
async def test_sources_returns_health(db_session, test_client):
    await _add_health(db_session, source="hackernews", status="healthy")
    resp = await test_client.get("/api/v1/sources")
    assert resp.status_code == 200
    assert "hackernews" in resp.json()


@pytest.mark.asyncio
async def test_sources_schema_fields(db_session, test_client):
    await _add_health(db_session, source="github")
    data = (await test_client.get("/api/v1/sources")).json()
    entry = data["github"]
    for field in ("status", "consecutive_failures"):
        assert field in entry


@pytest.mark.asyncio
async def test_sources_multiple_sources(db_session, test_client):
    await _add_health(db_session, source="hackernews")
    await _add_health(db_session, source="reddit")
    data = (await test_client.get("/api/v1/sources")).json()
    assert "hackernews" in data
    assert "reddit" in data


@pytest.mark.asyncio
async def test_sources_deduplicates_to_latest(db_session, test_client):
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    # Add two records for same source; latest should win
    h1 = SourceHealth(source="npm", status="degraded", consecutive_failures=1,
                      checked_at=now - timedelta(hours=2), last_success=now - timedelta(hours=2))
    h2 = SourceHealth(source="npm", status="healthy", consecutive_failures=0,
                      checked_at=now, last_success=now)
    db_session.add_all([h1, h2])
    await db_session.flush()
    data = (await test_client.get("/api/v1/sources")).json()
    assert data["npm"]["status"] == "healthy"


# ── GET /api/v1/sources/{name}/history ───────────────────────────────────────

@pytest.mark.asyncio
async def test_source_history_not_found(test_client):
    resp = await test_client.get("/api/v1/sources/nonexistent/history")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_source_history_returns_runs(db_session, test_client):
    await _add_run(db_session, source="bls", status="success")
    resp = await test_client.get("/api/v1/sources/bls/history")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


@pytest.mark.asyncio
async def test_source_history_schema_fields(db_session, test_client):
    await _add_run(db_session, source="fred")
    data = (await test_client.get("/api/v1/sources/fred/history")).json()[0]
    for field in ("id", "source", "started_at", "status", "signals_collected"):
        assert field in data


@pytest.mark.asyncio
async def test_source_history_filter_status(db_session, test_client):
    await _add_run(db_session, source="reddit", status="success")
    await _add_run(db_session, source="reddit", status="failed")
    resp = await test_client.get("/api/v1/sources/reddit/history?status=failed")
    assert all(r["status"] == "failed" for r in resp.json())


@pytest.mark.asyncio
async def test_source_history_pagination(db_session, test_client):
    for _ in range(5):
        await _add_run(db_session, source="npm")
    resp = await test_client.get("/api/v1/sources/npm/history?limit=2")
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_source_history_invalid_status(test_client):
    resp = await test_client.get("/api/v1/sources/x/history?status=invalid")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_source_history_multiple_sources_isolated(db_session, test_client):
    await _add_run(db_session, source="pypi")
    await _add_run(db_session, source="newsapi")
    resp = await test_client.get("/api/v1/sources/pypi/history")
    assert all(r["source"] == "pypi" for r in resp.json())
