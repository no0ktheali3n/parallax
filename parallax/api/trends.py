"""Trends time-series API endpoint."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.models import Signal, Topic
from parallax.schemas.api import TrendResponse

router = APIRouter(tags=["trends"])


@router.get("/trends", response_model=TrendResponse)
async def get_trends(
    topic_slug: str = Query(..., description="Topic slug to retrieve trends for"),
    days: int = Query(90, ge=1, le=365),
    granularity: str = Query("day", pattern="^(day|week|month)$"),
    db: AsyncSession = Depends(get_db),
) -> TrendResponse:
    """Time-series signal data for a topic, optionally bucketed by granularity."""
    topic_q = await db.execute(select(Topic).where(Topic.slug == topic_slug))
    topic = topic_q.scalar_one_or_none()
    if topic is None:
        raise HTTPException(status_code=404, detail=f"Topic '{topic_slug}' not found")

    since = datetime.now(timezone.utc) - timedelta(days=days)
    signals_q = await db.execute(
        select(Signal)
        .where(Signal.topic_id == topic.id)
        .where(Signal.timestamp >= since)
        .order_by(Signal.timestamp.asc())
    )
    signals = signals_q.scalars().all()

    if not signals:
        return TrendResponse(
            topic_slug=topic_slug,
            days=days,
            timestamps=[],
            values=[],
            source_breakdown={},
        )

    # Bucket signals by granularity
    def _bucket_key(ts: datetime) -> datetime:
        if granularity == "month":
            return ts.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if granularity == "week":
            return (ts - timedelta(days=ts.weekday())).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
        # day
        return ts.replace(hour=0, minute=0, second=0, microsecond=0)

    # Aggregate by bucket: sum values per bucket
    from collections import defaultdict

    buckets: dict[datetime, list[float]] = defaultdict(list)
    source_buckets: dict[str, dict[datetime, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )

    for sig in signals:
        key = _bucket_key(sig.timestamp)
        buckets[key].append(sig.value)
        source_buckets[sig.source][key].append(sig.value)

    sorted_keys = sorted(buckets.keys())
    timestamps = sorted_keys
    values = [sum(buckets[k]) / len(buckets[k]) for k in sorted_keys]

    source_breakdown: dict[str, list[float]] = {}
    for src, src_buckets in source_buckets.items():
        source_breakdown[src] = [
            sum(src_buckets[k]) / len(src_buckets[k]) if k in src_buckets else 0.0
            for k in sorted_keys
        ]

    return TrendResponse(
        topic_slug=topic_slug,
        days=days,
        timestamps=timestamps,
        values=values,
        source_breakdown=source_breakdown,
    )
