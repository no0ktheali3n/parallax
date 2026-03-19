"""Integration tests for the /api/v1/dashboard endpoint."""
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
    """FastAPI test client with DB dependency overridden to use in-memory fixture."""

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client
    app.dependency_overrides.clear()


# ── /health ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_health_endpoint(test_client: AsyncClient):
    resp = await test_client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


# ── /api/v1/dashboard — empty DB ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dashboard_empty_db(test_client: AsyncClient):
    resp = await test_client.get("/api/v1/dashboard")
    assert resp.status_code == 200
    body = resp.json()
    assert "top_opportunities" in body
    assert "source_health" in body
    assert "total_topics_tracked" in body
    assert body["top_opportunities"] == []
    assert body["total_topics_tracked"] == 0


# ── /api/v1/dashboard — with data ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dashboard_with_scored_topic(
    db_session: AsyncSession, test_client: AsyncClient
):
    now = datetime.now(timezone.utc)

    topic = Topic(slug="llm-agents", name="LLM Agents", category="ai_ml")
    db_session.add(topic)
    await db_session.flush()

    score = OpportunityScore(
        topic_id=topic.id,
        composite_score=85.5,
        trend_velocity=90.0,
        acceleration=75.0,
        volume_significance=80.0,
        anomaly_score=70.0,
        sentiment_score=65.0,
        competition_inverse=50.0,
        confidence=0.8,
        source_count=3,
        weights_snapshot={
            "trend_velocity": 0.25,
            "acceleration": 0.20,
            "volume_significance": 0.15,
            "anomaly_score": 0.15,
            "sentiment_score": 0.15,
            "competition_inverse": 0.10,
        },
        scored_at=now,
    )
    db_session.add(score)
    await db_session.flush()

    resp = await test_client.get("/api/v1/dashboard")
    assert resp.status_code == 200
    body = resp.json()

    assert body["total_topics_tracked"] == 1
    assert len(body["top_opportunities"]) == 1
    opp = body["top_opportunities"][0]
    assert opp["topic_slug"] == "llm-agents"
    assert opp["composite_score"] == 85.5
    assert opp["confidence"] == 0.8
    assert opp["source_count"] == 3
    assert "trend_velocity" in opp["component_scores"]


@pytest.mark.asyncio
async def test_dashboard_orders_by_score_desc(
    db_session: AsyncSession, test_client: AsyncClient
):
    now = datetime.now(timezone.utc)
    weights = {
        "trend_velocity": 0.25,
        "acceleration": 0.20,
        "volume_significance": 0.15,
        "anomaly_score": 0.15,
        "sentiment_score": 0.15,
        "competition_inverse": 0.10,
    }

    for slug, score_val in [("topic-low", 30.0), ("topic-high", 90.0), ("topic-mid", 60.0)]:
        t = Topic(slug=slug, name=slug.title())
        db_session.add(t)
        await db_session.flush()
        db_session.add(
            OpportunityScore(
                topic_id=t.id,
                composite_score=score_val,
                trend_velocity=score_val,
                acceleration=score_val,
                volume_significance=score_val,
                anomaly_score=score_val,
                sentiment_score=score_val,
                competition_inverse=score_val,
                confidence=0.5,
                source_count=1,
                weights_snapshot=weights,
                scored_at=now,
            )
        )
    await db_session.flush()

    resp = await test_client.get("/api/v1/dashboard")
    body = resp.json()
    scores = [o["composite_score"] for o in body["top_opportunities"]]
    assert scores == sorted(scores, reverse=True)
