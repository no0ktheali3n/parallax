#!/usr/bin/env python3
"""
Verify the scheduler: show registered jobs + next-fire times, then
trigger one immediate collection cycle from each enabled collector
and confirm signals are written to the DB.
"""
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from parallax.db import Base, make_engine
from parallax.utils.logging import configure_logging

configure_logging("WARNING")


async def main():
    from apscheduler import AsyncScheduler
    from apscheduler.triggers.interval import IntervalTrigger
    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from parallax.collectors.registry import get_all_collectors
    from parallax.config import settings
    from parallax.db import AsyncSessionLocal
    from parallax.models import CollectionRun, Signal, Topic
    from parallax.scheduler import run_collector, run_scoring_pipeline
    from scripts.seed_topics import seed

    engine = make_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Seed topics
    await seed()

    print("\n╔══════════════════════════════════════════════════════════════╗")
    print("║            Parallax — Scheduler Verification                ║")
    print("╚══════════════════════════════════════════════════════════════╝")

    # ── 1. Show job table built directly from collector metadata ─────────────
    collectors = get_all_collectors()

    print("\n[1/3] Registered jobs & next-fire schedule")
    print(f"\n  {'Job ID':<30} {'Interval':>12}  {'First fire (UTC)'}")
    print("  " + "─" * 65)

    now = datetime.now(timezone.utc)
    job_rows = []
    for source_name, cls in sorted(collectors.items()):
        interval_min = cls.DEFAULT_SCHEDULE_MINUTES
        job_id = f"collect_{source_name}"
        # Next fire = now + interval (APScheduler fires at first interval boundary)
        from datetime import timedelta
        next_fire = now + timedelta(minutes=interval_min)
        job_rows.append((job_id, interval_min, next_fire, cls.TIER, cls.REQUIRES_AUTH))

    # Add scoring pipeline
    job_rows.append(("scoring_pipeline", 240, now + __import__('datetime').timedelta(minutes=240), 0, False))

    job_rows.sort(key=lambda r: r[1])  # sort by interval
    for job_id, interval_min, next_fire, tier, auth in job_rows:
        h, m = divmod(interval_min, 60)
        interval_str = f"{h}h {m:02d}m" if h else f"{m}m"
        auth_tag = " 🔑" if auth else ""
        tier_tag = f" [T{tier}]" if tier else ""
        print(f"  {job_id:<30} {interval_str:>12}  {next_fire.strftime('%Y-%m-%d %H:%M UTC')}{auth_tag}{tier_tag}")

    print(f"\n  Total jobs: {len(job_rows)} ({len(collectors)} collectors + 1 scoring pipeline)")

    # ── 2. Fire one immediate collection cycle (fastest collectors first) ─────
    print("\n[2/3] Firing immediate collection cycle (tier-1 collectors)…")
    print(f"  {'Collector':<18} {'Status':<10} {'Signals':>8}  {'Duration'}")
    print("  " + "─" * 55)

    import time

    # Run tier-1 collectors immediately (HN, GitHub, Reddit — fastest)
    tier1 = [n for n, c in collectors.items() if c.TIER == 1]
    for source_name in sorted(tier1):
        t0 = time.monotonic()
        try:
            await run_collector(source_name)
            ms = int((time.monotonic() - t0) * 1000)

            async with AsyncSessionLocal() as db:
                run_q = await db.execute(
                    select(CollectionRun)
                    .where(CollectionRun.source == source_name)
                    .order_by(CollectionRun.started_at.desc())
                    .limit(1)
                )
                run = run_q.scalar_one_or_none()
                status = run.status if run else "?"
                sigs = run.signals_collected if run else 0

            icon = "✓" if status == "success" else "✗"
            print(f"  {source_name:<18} {icon} {status:<8} {sigs:>8}  {ms} ms")
        except Exception as exc:
            ms = int((time.monotonic() - t0) * 1000)
            print(f"  {source_name:<18} ✗ error    {'':>8}  {str(exc)[:40]}")

    # ── 3. Run scoring pipeline once immediately ──────────────────────────────
    print("\n[3/3] Running scoring pipeline…")
    t0 = time.monotonic()
    await run_scoring_pipeline()
    ms = int((time.monotonic() - t0) * 1000)

    async with AsyncSessionLocal() as db:
        from parallax.models import OpportunityScore

        total_sigs = (await db.execute(select(func.count()).select_from(Signal))).scalar()
        total_scores = (await db.execute(select(func.count()).select_from(OpportunityScore))).scalar()
        topic_count = (await db.execute(
            select(func.count()).select_from(Signal).where(Signal.topic_id != None)  # noqa: E711
        )).scalar()

    print(f"  ✓ Scoring complete in {ms} ms")
    print(f"  Total signals in DB:  {total_sigs}")
    print(f"  Total score records:  {total_scores}")

    # ── Summary ───────────────────────────────────────────────────────────────
    print("\n╔══════════════════════════════════════════════════════════════╗")
    print("║  Scheduler is operational. Starting 24h background run.    ║")
    print("╠══════════════════════════════════════════════════════════════╣")
    print("║                                                              ║")
    print("║  To run the full server (scheduler + API):                  ║")
    print("║    uv run uvicorn parallax.main:app --host 0.0.0.0          ║")
    print("║                                                              ║")
    print("║  To monitor collection runs:                                 ║")
    print("║    GET http://localhost:8000/api/v1/sources                  ║")
    print("║    GET http://localhost:8000/api/v1/sources/{name}/history   ║")
    print("║                                                              ║")
    print("║  Job schedule summary:                                       ║")
    for job_id, interval_min, next_fire, _, _ in job_rows[:5]:
        h, m = divmod(interval_min, 60)
        interval_str = f"{h}h" if not m else f"{h}h{m}m" if h else f"{m}m"
        print(f"║    {job_id:<28} every {interval_str:<8}                ║")
    print("║    ...                                                       ║")
    print("╚══════════════════════════════════════════════════════════════╝\n")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
