"""
APScheduler 4.x integration for periodic collection and scoring.

Collector jobs are registered at startup; the scoring pipeline runs every 4 h.
"""
from datetime import datetime, timezone

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from parallax.collectors.rate_limiter import CollectorGuard
from parallax.collectors.registry import get_all_collectors
from parallax.config import settings
from parallax.db import AsyncSessionLocal
from parallax.models import CollectionRun, SourceHealth

log = structlog.get_logger(__name__)


def create_scheduler(db_url: str | None = None):
    """Create APScheduler AsyncScheduler. db_url is reserved for future persistence."""
    from apscheduler import AsyncScheduler

    return AsyncScheduler()


def register_collection_jobs(scheduler) -> None:
    """Register all collector jobs and the scoring pipeline job."""
    from apscheduler.triggers.interval import IntervalTrigger

    collectors = get_all_collectors()
    for source_name, collector_cls in collectors.items():
        scheduler.add_schedule(
            run_collector,
            IntervalTrigger(minutes=collector_cls.DEFAULT_SCHEDULE_MINUTES),
            id=f"collect_{source_name}",
            kwargs={"source_name": source_name},
            conflict_policy="replace",  # replace existing on restart
        )
        log.info(
            "collector_job_registered",
            source=source_name,
            interval_minutes=collector_cls.DEFAULT_SCHEDULE_MINUTES,
        )

    scheduler.add_schedule(
        run_scoring_pipeline,
        IntervalTrigger(minutes=240),
        id="scoring_pipeline",
        conflict_policy="replace",
    )
    log.info("scoring_pipeline_job_registered", interval_minutes=240)


async def run_collector(source_name: str) -> None:
    """
    Execute a single collector run.

    1. Create CollectionRun record (status="running")
    2. Load active topic slugs from DB
    3. Instantiate collector + guard
    4. Run collector.collect(topics) guarded by rate limiter
    5. Write signals to DB
    6. Update CollectionRun status and SourceHealth
    """
    from parallax.models import Signal, Topic

    async with AsyncSessionLocal() as db:
        # 1. Create run record
        run = CollectionRun(
            source=source_name,
            status="running",
            started_at=datetime.now(timezone.utc),
        )
        db.add(run)
        await db.flush()
        run_id = run.id

        # 2. Load active topics
        from sqlalchemy import select

        result = await db.execute(select(Topic.slug).where(Topic.is_active == True))  # noqa: E712
        topics = list(result.scalars().all())

        # 3. Get collector class
        try:
            collectors = get_all_collectors()
            collector_cls = collectors[source_name]
        except KeyError:
            log.error("unknown_collector", source=source_name)
            run.status = "failed"
            run.completed_at = datetime.now(timezone.utc)
            await db.commit()
            return

        collector = collector_cls()
        guard = CollectorGuard(
            source_name=source_name,
            rate_limit=collector_cls.RATE_LIMIT,
            fail_max=collector_cls.CIRCUIT_BREAKER_FAIL_MAX,
            reset_timeout=collector_cls.CIRCUIT_BREAKER_RESET_SEC,
        )

        # 4. Collect
        signals_collected = 0
        errors: dict = {}
        try:
            await guard.acquire()
            collected = await collector.collect(topics)
            guard.record_success()

            # 5. Store signals
            for cs in collected:
                sig = Signal(
                    topic_id=None,  # orchestrator resolves topic_id by slug (Phase 2)
                    source=cs.source,
                    signal_type=cs.signal_type,
                    value=cs.value,
                    raw_data=cs.raw_data,
                    timestamp=cs.timestamp,
                    collection_run_id=run_id,
                )
                db.add(sig)
                signals_collected += 1

            run.status = "success"
        except Exception as exc:
            guard.record_failure()
            run.status = "failed"
            errors["error"] = str(exc)
            log.error("collector_run_failed", source=source_name, error=str(exc))

        # 6. Finalise run + health
        run.completed_at = datetime.now(timezone.utc)
        run.signals_collected = signals_collected
        run.errors = errors or None

        health = SourceHealth(
            source=source_name,
            status="healthy" if run.status == "success" else "down",
            last_success=run.completed_at if run.status == "success" else None,
            last_failure=run.completed_at if run.status == "failed" else None,
            last_error=errors.get("error"),
            consecutive_failures=0 if run.status == "success" else 1,
            checked_at=datetime.now(timezone.utc),
        )
        db.add(health)
        await db.commit()

    log.info(
        "collector_run_complete",
        source=source_name,
        status=run.status,
        signals=signals_collected,
    )


async def run_scoring_pipeline() -> None:
    """
    Recompute composite scores for all active topics.
    Phase 1 stub — full implementation in Phase 2 when cross-validation is wired up.
    """
    log.info("scoring_pipeline_started")
    # TODO Phase 2: load signals, normalize, compute component scores,
    #              compute composite, classify trends, persist OpportunityScore
    log.info("scoring_pipeline_complete")
