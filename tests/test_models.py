from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.models import (
    CollectionRun,
    GroundTruth,
    OpportunityScore,
    Signal,
    SourceHealth,
    Topic,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@pytest.mark.asyncio
async def test_create_topic(db_session: AsyncSession):
    topic = Topic(slug="llm-agents", name="LLM Agents", category="ai_ml")
    db_session.add(topic)
    await db_session.flush()

    result = await db_session.execute(select(Topic).where(Topic.slug == "llm-agents"))
    t = result.scalar_one()
    assert t.name == "LLM Agents"
    assert t.is_active is True
    assert t.first_seen is not None


@pytest.mark.asyncio
async def test_topic_unique_slug(db_session: AsyncSession):
    db_session.add(Topic(slug="unique-slug-1", name="Topic A"))
    await db_session.flush()
    db_session.add(Topic(slug="unique-slug-1", name="Topic B"))
    with pytest.raises(Exception):
        await db_session.flush()


@pytest.mark.asyncio
async def test_create_collection_run(db_session: AsyncSession):
    run = CollectionRun(source="hackernews", status="running")
    db_session.add(run)
    await db_session.flush()

    result = await db_session.execute(
        select(CollectionRun).where(CollectionRun.source == "hackernews")
    )
    r = result.scalar_one()
    assert r.status == "running"
    assert r.signals_collected == 0
    assert r.started_at is not None


@pytest.mark.asyncio
async def test_create_signal(db_session: AsyncSession):
    topic = Topic(slug="mlops", name="MLOps")
    db_session.add(topic)
    await db_session.flush()

    run = CollectionRun(source="hackernews", status="running")
    db_session.add(run)
    await db_session.flush()

    signal = Signal(
        topic_id=topic.id,
        source="hackernews",
        signal_type="hn_story_score",
        value=245.0,
        timestamp=_utcnow(),
        collection_run_id=run.id,
        raw_data={"id": 12345, "url": "https://example.com"},
    )
    db_session.add(signal)
    await db_session.flush()

    result = await db_session.execute(select(Signal).where(Signal.topic_id == topic.id))
    s = result.scalar_one()
    assert s.value == 245.0
    assert s.source == "hackernews"
    assert s.raw_data["id"] == 12345
    assert s.timestamp.tzinfo is not None


@pytest.mark.asyncio
async def test_create_opportunity_score(db_session: AsyncSession):
    topic = Topic(slug="edge-computing", name="Edge Computing")
    db_session.add(topic)
    await db_session.flush()

    score = OpportunityScore(
        topic_id=topic.id,
        composite_score=72.5,
        trend_velocity=80.0,
        acceleration=65.0,
        volume_significance=70.0,
        anomaly_score=55.0,
        sentiment_score=60.0,
        competition_inverse=45.0,
        confidence=0.75,
        source_count=3,
        weights_snapshot={
            "trend_velocity": 0.25,
            "acceleration": 0.20,
            "volume_significance": 0.15,
            "anomaly_score": 0.15,
            "sentiment_score": 0.15,
            "competition_inverse": 0.10,
        },
    )
    db_session.add(score)
    await db_session.flush()

    result = await db_session.execute(
        select(OpportunityScore).where(OpportunityScore.topic_id == topic.id)
    )
    os_ = result.scalar_one()
    assert os_.composite_score == 72.5
    assert os_.confidence == 0.75
    assert os_.weights_snapshot["trend_velocity"] == 0.25


@pytest.mark.asyncio
async def test_create_source_health(db_session: AsyncSession):
    health = SourceHealth(
        source="hackernews",
        status="healthy",
        last_success=_utcnow(),
        consecutive_failures=0,
        avg_response_ms=120.5,
    )
    db_session.add(health)
    await db_session.flush()

    result = await db_session.execute(
        select(SourceHealth).where(SourceHealth.source == "hackernews")
    )
    h = result.scalar_one()
    assert h.status == "healthy"
    assert h.avg_response_ms == 120.5


@pytest.mark.asyncio
async def test_create_ground_truth(db_session: AsyncSession):
    topic = Topic(slug="kubernetes-ecosystem", name="Kubernetes Ecosystem")
    db_session.add(topic)
    await db_session.flush()

    gt = GroundTruth(
        topic_id=topic.id,
        outcome="success",
        outcome_metric=0.95,
        outcome_source="manual",
        observation_date=_utcnow(),
        context={"notes": "Grew massively after 2016"},
    )
    db_session.add(gt)
    await db_session.flush()

    result = await db_session.execute(
        select(GroundTruth).where(GroundTruth.topic_id == topic.id)
    )
    g = result.scalar_one()
    assert g.outcome == "success"
    assert g.outcome_metric == 0.95
    assert g.context["notes"] == "Grew massively after 2016"


@pytest.mark.asyncio
async def test_signal_timezone_aware(db_session: AsyncSession):
    """All timestamps must be timezone-aware UTC."""
    topic = Topic(slug="tz-test-topic", name="TZ Test")
    db_session.add(topic)
    await db_session.flush()

    now = _utcnow()
    signal = Signal(
        topic_id=topic.id,
        source="test",
        signal_type="test_type",
        value=1.0,
        timestamp=now,
    )
    db_session.add(signal)
    await db_session.flush()

    result = await db_session.execute(select(Signal).where(Signal.source == "test"))
    s = result.scalar_one()
    assert s.timestamp.tzinfo is not None
