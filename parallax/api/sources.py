"""Sources health and collection run history endpoints."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parallax.db import get_db
from parallax.models import CollectionRun, SourceHealth
from parallax.schemas.api import CollectionRunResponse
from parallax.schemas.dashboard import SourceStatus

router = APIRouter(tags=["sources"])


@router.get("/sources", response_model=dict[str, SourceStatus])
async def list_sources(db: AsyncSession = Depends(get_db)) -> dict[str, SourceStatus]:
    """Current health status for all known sources."""
    rows = (await db.execute(select(SourceHealth))).scalars().all()

    # Keep only the most recent record per source
    latest: dict[str, SourceHealth] = {}
    for h in rows:
        if h.source not in latest or h.checked_at > latest[h.source].checked_at:
            latest[h.source] = h

    return {
        src: SourceStatus(
            status=h.status,
            last_success=h.last_success,
            last_failure=h.last_failure,
            consecutive_failures=h.consecutive_failures,
            avg_response_ms=h.avg_response_ms,
        )
        for src, h in latest.items()
    }


@router.get("/sources/{name}/history", response_model=list[CollectionRunResponse])
async def source_history(
    name: str,
    status: Optional[str] = Query(
        None, pattern="^(running|success|partial|failed)$"
    ),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[CollectionRunResponse]:
    """Collection run history for a specific source."""
    # Verify at least one run exists for this source
    check_q = await db.execute(
        select(CollectionRun).where(CollectionRun.source == name).limit(1)
    )
    if check_q.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail=f"Source '{name}' not found")

    q = select(CollectionRun).where(CollectionRun.source == name)
    if status:
        q = q.where(CollectionRun.status == status)
    q = q.order_by(CollectionRun.started_at.desc()).offset(skip).limit(limit)

    runs = (await db.execute(q)).scalars().all()
    return [
        CollectionRunResponse(
            id=r.id,
            source=r.source,
            started_at=r.started_at,
            completed_at=r.completed_at,
            status=r.status,
            signals_collected=r.signals_collected,
            errors=r.errors,
        )
        for r in runs
    ]
