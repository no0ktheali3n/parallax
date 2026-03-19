"""Tests for /api/v1/topics endpoints."""
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.main import app
from parallax.models import OpportunityScore, Signal, Topic


@pytest_asyncio.fixture
async def test_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


def _weights():
    return {
        "trend_velocity": 0.25, "acceleration": 0.20, "volume_significance": 0.15,
        "anomaly_score": 0.15, "sentiment_score": 0.15, "competition_inverse": 0.10,
    }


async def _add_topic(db, slug="llm-agents", name="LLM Agents", category="ai_ml", **kw):
    t = Topic(slug=slug, name=name, category=category, **kw)
    db.add(t)
    await db.flush()
    return t


async def _add_signal(db, topic_id, source="hackernews", signal_type="hn_story_score", value=100.0):
    now = datetime.now(timezone.utc)
    s = Signal(
        topic_id=topic_id, source=source, signal_type=signal_type,
        value=value, timestamp=now, collected_at=now,
    )
    db.add(s)
    await db.flush()
    return s


# ── GET /api/v1/topics ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_topics_empty(test_client):
    resp = await test_client.get("/api/v1/topics")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_topics_returns_active(db_session, test_client):
    await _add_topic(db_session)
    resp = await test_client.get("/api/v1/topics")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["slug"] == "llm-agents"
    assert data[0]["is_active"] is True


@pytest.mark.asyncio
async def test_list_topics_filter_category(db_session, test_client):
    await _add_topic(db_session, slug="t1", name="T1", category="ai_ml")
    await _add_topic(db_session, slug="t2", name="T2", category="fintech")
    resp = await test_client.get("/api/v1/topics?category=ai_ml")
    slugs = [t["slug"] for t in resp.json()]
    assert "t1" in slugs
    assert "t2" not in slugs


@pytest.mark.asyncio
async def test_list_topics_filter_growth_class(db_session, test_client):
    await _add_topic(db_session, slug="g1", name="G1", growth_class="exploding")
    await _add_topic(db_session, slug="g2", name="G2", growth_class="regular")
    resp = await test_client.get("/api/v1/topics?growth_class=exploding")
    assert all(t["growth_class"] == "exploding" for t in resp.json())


@pytest.mark.asyncio
async def test_list_topics_pagination(db_session, test_client):
    for i in range(5):
        await _add_topic(db_session, slug=f"pag-{i}", name=f"Pag {i}")
    resp = await test_client.get("/api/v1/topics?limit=2&skip=0")
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_list_topics_schema_fields(db_session, test_client):
    await _add_topic(db_session, slug="schema-topic", name="Schema Topic")
    data = (await test_client.get("/api/v1/topics")).json()[0]
    for field in ("slug", "name", "category", "is_active", "first_seen", "last_updated"):
        assert field in data


# ── GET /api/v1/topics/{slug} ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_topic_not_found(test_client):
    resp = await test_client.get("/api/v1/topics/nonexistent")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_topic_returns_detail(db_session, test_client):
    t = await _add_topic(db_session)
    resp = await test_client.get(f"/api/v1/topics/{t.slug}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["slug"] == "llm-agents"
    assert "latest_score" in data
    assert "signal_count" in data
    assert "source_count" in data


@pytest.mark.asyncio
async def test_get_topic_with_score(db_session, test_client):
    now = datetime.now(timezone.utc)
    t = await _add_topic(db_session, slug="scored-topic", name="Scored Topic")
    db_session.add(OpportunityScore(
        topic_id=t.id, composite_score=75.0, trend_velocity=80.0,
        acceleration=70.0, volume_significance=60.0, anomaly_score=50.0,
        sentiment_score=55.0, competition_inverse=40.0,
        confidence=0.7, source_count=3, weights_snapshot=_weights(), scored_at=now,
    ))
    await db_session.flush()
    data = (await test_client.get("/api/v1/topics/scored-topic")).json()
    assert data["latest_score"] == 75.0
    assert data["latest_confidence"] == 0.7


@pytest.mark.asyncio
async def test_get_topic_with_signals(db_session, test_client):
    t = await _add_topic(db_session, slug="sig-topic", name="Sig Topic")
    await _add_signal(db_session, t.id, source="hackernews")
    await _add_signal(db_session, t.id, source="github")
    data = (await test_client.get("/api/v1/topics/sig-topic")).json()
    assert data["signal_count"] == 2
    assert data["source_count"] == 2


# ── GET /api/v1/topics/{slug}/signals ────────────────────────────────────────

@pytest.mark.asyncio
async def test_topic_signals_not_found(test_client):
    resp = await test_client.get("/api/v1/topics/ghost/signals")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_topic_signals_empty(db_session, test_client):
    await _add_topic(db_session, slug="no-sigs", name="No Sigs")
    resp = await test_client.get("/api/v1/topics/no-sigs/signals")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_topic_signals_returns_list(db_session, test_client):
    t = await _add_topic(db_session, slug="has-sigs", name="Has Sigs")
    await _add_signal(db_session, t.id)
    await _add_signal(db_session, t.id)
    resp = await test_client.get("/api/v1/topics/has-sigs/signals")
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_topic_signals_filter_source(db_session, test_client):
    t = await _add_topic(db_session, slug="src-filter", name="Src Filter")
    await _add_signal(db_session, t.id, source="hackernews")
    await _add_signal(db_session, t.id, source="github")
    resp = await test_client.get("/api/v1/topics/src-filter/signals?source=hackernews")
    assert all(s["source"] == "hackernews" for s in resp.json())


@pytest.mark.asyncio
async def test_topic_signals_filter_signal_type(db_session, test_client):
    t = await _add_topic(db_session, slug="type-filter", name="Type Filter")
    await _add_signal(db_session, t.id, signal_type="hn_story_score")
    await _add_signal(db_session, t.id, signal_type="github_star_count")
    resp = await test_client.get("/api/v1/topics/type-filter/signals?signal_type=hn_story_score")
    assert all(s["signal_type"] == "hn_story_score" for s in resp.json())


@pytest.mark.asyncio
async def test_topic_signals_schema_fields(db_session, test_client):
    t = await _add_topic(db_session, slug="schema-sigs", name="Schema Sigs")
    await _add_signal(db_session, t.id)
    data = (await test_client.get("/api/v1/topics/schema-sigs/signals")).json()[0]
    for field in ("id", "source", "signal_type", "value", "timestamp", "collected_at"):
        assert field in data


@pytest.mark.asyncio
async def test_topic_signals_pagination(db_session, test_client):
    t = await _add_topic(db_session, slug="pag-sigs", name="Pag Sigs")
    for _ in range(5):
        await _add_signal(db_session, t.id)
    resp = await test_client.get("/api/v1/topics/pag-sigs/signals?limit=2")
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_topic_signals_invalid_date(db_session, test_client):
    await _add_topic(db_session, slug="date-topic", name="Date Topic")
    resp = await test_client.get("/api/v1/topics/date-topic/signals?start_date=not-a-date")
    assert resp.status_code == 422
