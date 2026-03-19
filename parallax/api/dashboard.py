from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.models import OpportunityScore, SourceHealth, Topic
from parallax.schemas.dashboard import DashboardResponse, OpportunitySummary, SourceStatus

log = structlog.get_logger(__name__)

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardResponse)
async def get_dashboard(db: AsyncSession = Depends(get_db)) -> DashboardResponse:
    """
    Aggregate dashboard: top opportunities, source health, and metadata.
    Returns top 20 topics by composite score.
    """
    # ── Top opportunities ──────────────────────────────────────────────────────
    # Latest score per topic: subquery gets max scored_at per topic_id
    latest_subq = (
        select(
            OpportunityScore.topic_id,
            func.max(OpportunityScore.scored_at).label("max_scored_at"),
        )
        .group_by(OpportunityScore.topic_id)
        .subquery()
    )

    scores_q = await db.execute(
        select(OpportunityScore, Topic)
        .join(
            latest_subq,
            (OpportunityScore.topic_id == latest_subq.c.topic_id)
            & (OpportunityScore.scored_at == latest_subq.c.max_scored_at),
        )
        .join(Topic, Topic.id == OpportunityScore.topic_id)
        .where(Topic.is_active == True)  # noqa: E712
        .order_by(OpportunityScore.composite_score.desc())
        .limit(20)
    )
    rows = scores_q.all()

    top_opportunities: list[OpportunitySummary] = [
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

    # ── Last scoring run ───────────────────────────────────────────────────────
    last_run_q = await db.execute(
        select(func.max(OpportunityScore.scored_at))
    )
    last_scoring_run: datetime | None = last_run_q.scalar()

    # ── Total active topics ────────────────────────────────────────────────────
    total_q = await db.execute(
        select(func.count()).select_from(Topic).where(Topic.is_active == True)  # noqa: E712
    )
    total_topics = total_q.scalar() or 0

    # ── Source health ──────────────────────────────────────────────────────────
    # Latest health record per source
    health_q = await db.execute(select(SourceHealth))
    health_rows = health_q.scalars().all()

    source_health: dict[str, SourceStatus] = {}
    for h in health_rows:
        if h.source not in source_health or (
            h.checked_at > source_health[h.source].last_success  # type: ignore[operator]
        ):
            source_health[h.source] = SourceStatus(
                status=h.status,
                last_success=h.last_success,
                last_failure=h.last_failure,
                consecutive_failures=h.consecutive_failures,
                avg_response_ms=h.avg_response_ms,
            )

    return DashboardResponse(
        top_opportunities=top_opportunities,
        source_health=source_health,
        last_scoring_run=last_scoring_run,
        total_topics_tracked=total_topics,
    )
