"""Topics API endpoints."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.models import OpportunityScore, Signal, Topic
from parallax.schemas.api import SignalResponse, TopicDetail, TopicSchema

router = APIRouter(tags=["topics"])


@router.get("/topics", response_model=list[TopicSchema])
async def list_topics(
    category: Optional[str] = Query(None),
    growth_class: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[TopicSchema]:
    """List all active topics with optional filtering."""
    q = select(Topic).where(Topic.is_active == True)  # noqa: E712
    if category:
        q = q.where(Topic.category == category)
    if growth_class:
        q = q.where(Topic.growth_class == growth_class)
    q = q.order_by(Topic.name).offset(skip).limit(limit)

    rows = await db.execute(q)
    topics = rows.scalars().all()
    return [
        TopicSchema(
            slug=t.slug,
            name=t.name,
            category=t.category,
            growth_class=t.growth_class,
            speed_class=t.speed_class,
            seasonality=t.seasonality,
            first_seen=t.first_seen,
            last_updated=t.last_updated,
            is_active=t.is_active,
        )
        for t in topics
    ]


@router.get("/topics/{slug}", response_model=TopicDetail)
async def get_topic(slug: str, db: AsyncSession = Depends(get_db)) -> TopicDetail:
    """Single topic with latest score and signal statistics."""
    topic_q = await db.execute(select(Topic).where(Topic.slug == slug))
    topic = topic_q.scalar_one_or_none()
    if topic is None:
        raise HTTPException(status_code=404, detail=f"Topic '{slug}' not found")

    # Latest score
    latest_score_q = await db.execute(
        select(OpportunityScore)
        .where(OpportunityScore.topic_id == topic.id)
        .order_by(OpportunityScore.scored_at.desc())
        .limit(1)
    )
    latest_score = latest_score_q.scalar_one_or_none()

    # Signal statistics
    stats_q = await db.execute(
        select(
            func.count(Signal.id).label("signal_count"),
            func.count(Signal.source.distinct()).label("source_count"),
        ).where(Signal.topic_id == topic.id)
    )
    stats = stats_q.one()

    return TopicDetail(
        slug=topic.slug,
        name=topic.name,
        category=topic.category,
        growth_class=topic.growth_class,
        speed_class=topic.speed_class,
        seasonality=topic.seasonality,
        first_seen=topic.first_seen,
        last_updated=topic.last_updated,
        is_active=topic.is_active,
        latest_score=latest_score.composite_score if latest_score else None,
        latest_confidence=latest_score.confidence if latest_score else None,
        source_count=stats.source_count or 0,
        signal_count=stats.signal_count or 0,
    )


@router.get("/topics/{slug}/signals", response_model=list[SignalResponse])
async def get_topic_signals(
    slug: str,
    source: Optional[str] = Query(None),
    signal_type: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None, description="ISO date string"),
    end_date: Optional[str] = Query(None, description="ISO date string"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> list[SignalResponse]:
    """Signal history for a topic with optional source/type/date filtering."""
    from datetime import datetime, timezone

    topic_q = await db.execute(select(Topic).where(Topic.slug == slug))
    topic = topic_q.scalar_one_or_none()
    if topic is None:
        raise HTTPException(status_code=404, detail=f"Topic '{slug}' not found")

    q = select(Signal).where(Signal.topic_id == topic.id)
    if source:
        q = q.where(Signal.source == source)
    if signal_type:
        q = q.where(Signal.signal_type == signal_type)
    if start_date:
        try:
            dt = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
            q = q.where(Signal.timestamp >= dt)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid start_date format")
    if end_date:
        try:
            dt = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
            q = q.where(Signal.timestamp <= dt)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid end_date format")

    q = q.order_by(Signal.timestamp.desc()).offset(skip).limit(limit)
    rows = await db.execute(q)
    signals = rows.scalars().all()

    return [
        SignalResponse(
            id=s.id,
            source=s.source,
            signal_type=s.signal_type,
            value=s.value,
            timestamp=s.timestamp,
            collected_at=s.collected_at,
            raw_data=s.raw_data,
        )
        for s in signals
    ]
