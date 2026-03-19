"""Tests for /api/v1/scores endpoints."""
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.main import app
from parallax.models import OpportunityScore, Topic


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


async def _add_scored_topic(db, slug, composite=70.0, confidence=0.6,
                             category=None, growth_class=None, vol_sig=60.0, comp_inv=40.0):
    t = Topic(slug=slug, name=slug.title(), category=category, growth_class=growth_class)
    db.add(t)
    await db.flush()
    db.add(OpportunityScore(
        topic_id=t.id, composite_score=composite,
        trend_velocity=composite, acceleration=composite,
        volume_significance=vol_sig, anomaly_score=composite,
        sentiment_score=composite, competition_inverse=comp_inv,
        confidence=confidence, source_count=2,
        weights_snapshot=_weights(), scored_at=datetime.now(timezone.utc),
    ))
    await db.flush()
    return t


# ── GET /api/v1/scores ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_scores_empty(test_client):
    resp = await test_client.get("/api/v1/scores")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_scores_returns_list(db_session, test_client):
    await _add_scored_topic(db_session, "topic-a", composite=80.0)
    resp = await test_client.get("/api/v1/scores")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


@pytest.mark.asyncio
async def test_scores_sorted_desc_by_default(db_session, test_client):
    for slug, score in [("low", 30.0), ("high", 90.0), ("mid", 60.0)]:
        await _add_scored_topic(db_session, f"sort-{slug}", composite=score)
    resp = await test_client.get("/api/v1/scores")
    scores = [o["composite_score"] for o in resp.json()]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.asyncio
async def test_scores_sort_by_confidence(db_session, test_client):
    await _add_scored_topic(db_session, "conf-a", confidence=0.9)
    await _add_scored_topic(db_session, "conf-b", confidence=0.3)
    resp = await test_client.get("/api/v1/scores?sort_by=confidence")
    confs = [o["confidence"] for o in resp.json()]
    assert confs == sorted(confs, reverse=True)


@pytest.mark.asyncio
async def test_scores_filter_category(db_session, test_client):
    await _add_scored_topic(db_session, "cat-ai", category="ai_ml")
    await _add_scored_topic(db_session, "cat-fin", category="fintech")
    resp = await test_client.get("/api/v1/scores?category=ai_ml")
    assert all(o["category"] == "ai_ml" for o in resp.json())


@pytest.mark.asyncio
async def test_scores_filter_growth_class(db_session, test_client):
    await _add_scored_topic(db_session, "gc-exploding", growth_class="exploding")
    await _add_scored_topic(db_session, "gc-regular", growth_class="regular")
    resp = await test_client.get("/api/v1/scores?growth_class=exploding")
    assert all(o["growth_class"] == "exploding" for o in resp.json())


@pytest.mark.asyncio
async def test_scores_filter_min_confidence(db_session, test_client):
    await _add_scored_topic(db_session, "hi-conf", confidence=0.9)
    await _add_scored_topic(db_session, "lo-conf", confidence=0.2)
    resp = await test_client.get("/api/v1/scores?min_confidence=0.5")
    assert all(o["confidence"] >= 0.5 for o in resp.json())


@pytest.mark.asyncio
async def test_scores_pagination(db_session, test_client):
    for i in range(5):
        await _add_scored_topic(db_session, f"pag-sc-{i}")
    resp = await test_client.get("/api/v1/scores?limit=2")
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_scores_schema_fields(db_session, test_client):
    await _add_scored_topic(db_session, "schema-score")
    data = (await test_client.get("/api/v1/scores")).json()[0]
    for field in ("topic_slug", "composite_score", "confidence", "component_scores", "source_count", "scored_at"):
        assert field in data
    assert "trend_velocity" in data["component_scores"]


@pytest.mark.asyncio
async def test_scores_invalid_sort_by(test_client):
    resp = await test_client.get("/api/v1/scores?sort_by=invalid")
    assert resp.status_code == 422


# ── GET /api/v1/scores/heatmap ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_heatmap_empty(test_client):
    resp = await test_client.get("/api/v1/scores/heatmap")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_heatmap_returns_points(db_session, test_client):
    await _add_scored_topic(db_session, "heat-a", vol_sig=70.0, comp_inv=80.0)
    resp = await test_client.get("/api/v1/scores/heatmap")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


@pytest.mark.asyncio
async def test_heatmap_schema_fields(db_session, test_client):
    await _add_scored_topic(db_session, "heat-schema")
    data = (await test_client.get("/api/v1/scores/heatmap")).json()[0]
    for field in ("topic_slug", "topic_name", "composite_score",
                  "volume_significance", "competition_inverse", "confidence"):
        assert field in data


@pytest.mark.asyncio
async def test_heatmap_values_in_range(db_session, test_client):
    await _add_scored_topic(db_session, "heat-range", composite=75.0,
                             confidence=0.8, vol_sig=65.0, comp_inv=45.0)
    point = (await test_client.get("/api/v1/scores/heatmap")).json()[0]
    assert 0.0 <= point["composite_score"] <= 100.0
    assert 0.0 <= point["confidence"] <= 1.0
    assert 0.0 <= point["volume_significance"] <= 100.0
    assert 0.0 <= point["competition_inverse"] <= 100.0


@pytest.mark.asyncio
async def test_heatmap_filter_category(db_session, test_client):
    await _add_scored_topic(db_session, "heat-ai", category="ai_ml")
    await _add_scored_topic(db_session, "heat-fin", category="fintech")
    resp = await test_client.get("/api/v1/scores/heatmap?category=ai_ml")
    slugs = [p["topic_slug"] for p in resp.json()]
    assert "heat-ai" in slugs
    assert "heat-fin" not in slugs
