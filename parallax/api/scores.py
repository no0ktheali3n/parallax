"""Scores and opportunity ranking API endpoints."""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.models import OpportunityScore, Topic
from parallax.schemas.api import HeatmapPoint
from parallax.schemas.dashboard import OpportunitySummary

router = APIRouter(tags=["scores"])

_SORT_COLUMNS = {
    "composite_score": OpportunityScore.composite_score,
    "confidence": OpportunityScore.confidence,
    "trend_velocity": OpportunityScore.trend_velocity,
}


def _latest_score_subq():
    return (
        select(
            OpportunityScore.topic_id,
            func.max(OpportunityScore.scored_at).label("max_scored_at"),
        )
        .group_by(OpportunityScore.topic_id)
        .subquery()
    )


@router.get("/scores", response_model=list[OpportunitySummary])
async def list_scores(
    category: Optional[str] = Query(None),
    growth_class: Optional[str] = Query(None),
    min_confidence: Optional[float] = Query(None, ge=0.0, le=1.0),
    sort_by: str = Query("composite_score", pattern="^(composite_score|confidence|trend_velocity)$"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[OpportunitySummary]:
    """Ranked opportunity list with filtering and sorting."""
    latest_subq = _latest_score_subq()
    sort_col = _SORT_COLUMNS.get(sort_by, OpportunityScore.composite_score)

    q = (
        select(OpportunityScore, Topic)
        .join(
            latest_subq,
            (OpportunityScore.topic_id == latest_subq.c.topic_id)
            & (OpportunityScore.scored_at == latest_subq.c.max_scored_at),
        )
        .join(Topic, Topic.id == OpportunityScore.topic_id)
        .where(Topic.is_active == True)  # noqa: E712
    )

    if category:
        q = q.where(Topic.category == category)
    if growth_class:
        q = q.where(Topic.growth_class == growth_class)
    if min_confidence is not None:
        q = q.where(OpportunityScore.confidence >= min_confidence)

    q = q.order_by(sort_col.desc()).offset(skip).limit(limit)
    rows = (await db.execute(q)).all()

    return [
        OpportunitySummary(
            topic_slug=topic.slug,
            topic_name=topic.name,
            category=topic.category,
            composite_score=score.composite_score,
            confidence=score.confidence,
            growth_class=topic.growth_class,
            speed_class=topic.speed_class,
            sparkline_7d=[],
            component_scores={
                "trend_velocity": score.trend_velocity,
                "acceleration": score.acceleration,
                "volume_significance": score.volume_significance,
                "anomaly_score": score.anomaly_score,
                "sentiment_score": score.sentiment_score,
                "competition_inverse": score.competition_inverse,
            },
            source_count=score.source_count,
            scored_at=score.scored_at,
        )
        for score, topic in rows
    ]


@router.get("/scores/heatmap", response_model=list[HeatmapPoint])
async def scores_heatmap(
    category: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
) -> list[HeatmapPoint]:
    """Demand-vs-competition heatmap data points."""
    latest_subq = _latest_score_subq()

    q = (
        select(OpportunityScore, Topic)
        .join(
            latest_subq,
            (OpportunityScore.topic_id == latest_subq.c.topic_id)
            & (OpportunityScore.scored_at == latest_subq.c.max_scored_at),
        )
        .join(Topic, Topic.id == OpportunityScore.topic_id)
        .where(Topic.is_active == True)  # noqa: E712
    )
    if category:
        q = q.where(Topic.category == category)

    rows = (await db.execute(q)).all()

    return [
        HeatmapPoint(
            topic_slug=topic.slug,
            topic_name=topic.name,
            composite_score=score.composite_score,
            volume_significance=score.volume_significance,
            competition_inverse=score.competition_inverse,
            confidence=score.confidence,
            growth_class=topic.growth_class,
            category=topic.category,
        )
        for score, topic in rows
    ]
