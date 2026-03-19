"""Tests for /api/v1/trends endpoint."""
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.main import app
from parallax.models import Signal, Topic


@pytest_asyncio.fixture
async def test_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


async def _add_topic(db, slug="llm-agents", name="LLM Agents"):
    t = Topic(slug=slug, name=name)
    db.add(t)
    await db.flush()
    return t


async def _add_signal(db, topic_id, days_ago=1, source="hackernews", value=100.0):
    ts = datetime.now(timezone.utc) - timedelta(days=days_ago)
    s = Signal(
        topic_id=topic_id, source=source, signal_type="hn_story_score",
        value=value, timestamp=ts, collected_at=ts,
    )
    db.add(s)
    await db.flush()
    return s


# ── GET /api/v1/trends ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_trends_missing_slug(test_client):
    resp = await test_client.get("/api/v1/trends")
    assert resp.status_code == 422  # topic_slug is required


@pytest.mark.asyncio
async def test_trends_topic_not_found(test_client):
    resp = await test_client.get("/api/v1/trends?topic_slug=ghost")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_trends_no_signals_returns_empty(db_session, test_client):
    await _add_topic(db_session, slug="empty-trend", name="Empty Trend")
    resp = await test_client.get("/api/v1/trends?topic_slug=empty-trend")
    assert resp.status_code == 200
    body = resp.json()
    assert body["timestamps"] == []
    assert body["values"] == []
    assert body["source_breakdown"] == {}


@pytest.mark.asyncio
async def test_trends_returns_schema(db_session, test_client):
    t = await _add_topic(db_session, slug="trend-schema", name="Trend Schema")
    await _add_signal(db_session, t.id, days_ago=1)
    resp = await test_client.get("/api/v1/trends?topic_slug=trend-schema")
    assert resp.status_code == 200
    body = resp.json()
    for field in ("topic_slug", "days", "timestamps", "values", "source_breakdown"):
        assert field in body


@pytest.mark.asyncio
async def test_trends_timestamps_and_values_same_length(db_session, test_client):
    t = await _add_topic(db_session, slug="ts-len", name="TS Len")
    for i in range(3):
        await _add_signal(db_session, t.id, days_ago=i + 1)
    resp = await test_client.get("/api/v1/trends?topic_slug=ts-len")
    body = resp.json()
    assert len(body["timestamps"]) == len(body["values"])


@pytest.mark.asyncio
async def test_trends_source_breakdown_populated(db_session, test_client):
    t = await _add_topic(db_session, slug="src-breakdown", name="Src Breakdown")
    await _add_signal(db_session, t.id, source="hackernews", days_ago=2)
    await _add_signal(db_session, t.id, source="github", days_ago=1)
    resp = await test_client.get("/api/v1/trends?topic_slug=src-breakdown")
    breakdown = resp.json()["source_breakdown"]
    assert "hackernews" in breakdown or "github" in breakdown


@pytest.mark.asyncio
async def test_trends_respects_days_filter(db_session, test_client):
    t = await _add_topic(db_session, slug="days-filter", name="Days Filter")
    await _add_signal(db_session, t.id, days_ago=5)   # within 10 days
    await _add_signal(db_session, t.id, days_ago=30)  # outside 10 days
    resp = await test_client.get("/api/v1/trends?topic_slug=days-filter&days=10")
    body = resp.json()
    assert len(body["values"]) == 1
    assert body["days"] == 10


@pytest.mark.asyncio
async def test_trends_granularity_day(db_session, test_client):
    t = await _add_topic(db_session, slug="gran-day", name="Gran Day")
    # Two signals same day → should merge into one bucket
    now = datetime.now(timezone.utc)
    for _ in range(2):
        db_session.add(Signal(
            topic_id=t.id, source="hackernews", signal_type="hn_story_score",
            value=50.0, timestamp=now, collected_at=now,
        ))
    await db_session.flush()
    resp = await test_client.get("/api/v1/trends?topic_slug=gran-day&granularity=day")
    assert len(resp.json()["values"]) == 1


@pytest.mark.asyncio
async def test_trends_invalid_granularity(test_client):
    resp = await test_client.get("/api/v1/trends?topic_slug=x&granularity=hour")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_trends_topic_slug_in_response(db_session, test_client):
    t = await _add_topic(db_session, slug="slug-echo", name="Slug Echo")
    await _add_signal(db_session, t.id)
    body = (await test_client.get("/api/v1/trends?topic_slug=slug-echo")).json()
    assert body["topic_slug"] == "slug-echo"
