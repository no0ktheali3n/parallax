#!/usr/bin/env python3
"""
Manual single-cycle collection + scoring for development/testing.

Runs the HackerNews collector against seeded topics, matches stories to topics
by keyword, stores signals, then computes and persists OpportunityScores.
"""
import asyncio
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from parallax.analysis.classifier import classify_trend
from parallax.analysis.normalizer import log_then_percentile, percentile_rank
from parallax.analysis.scorer import compute_composite
from parallax.collectors.hackernews import HackerNewsCollector
from parallax.collectors.rate_limiter import CollectorGuard
from parallax.config import settings
from parallax.db import Base, make_engine
from parallax.models import CollectionRun, OpportunityScore, Signal, SourceHealth, Topic
from parallax.utils.logging import configure_logging

log = structlog.get_logger(__name__)


# ── Topic matching ─────────────────────────────────────────────────────────────

def find_matching_topics(title: str, topics: list[Topic]) -> list[Topic]:
    """
    Match a story title against seeded topics.

    A topic matches if:
    - the topic name appears verbatim in the title, OR
    - any slug token longer than 3 chars appears in the title
    """
    title_lower = title.lower()
    matched: list[Topic] = []
    for topic in topics:
        if topic.name.lower() in title_lower:
            matched.append(topic)
            continue
        tokens = [w for w in topic.slug.split("-") if len(w) > 3]
        if tokens and any(tok in title_lower for tok in tokens):
            matched.append(topic)
    return matched


# ── Collection ─────────────────────────────────────────────────────────────────

async def run_hn_collection(db, topics: list[Topic]) -> dict[int, list[float]]:
    """Fetch HN top stories, match to topics, persist Signal rows."""
    collector = HackerNewsCollector()
    guard = CollectorGuard("hackernews", rate_limit=5.0, fail_max=5)

    run = CollectionRun(
        source="hackernews",
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.flush()

    print("  Fetching HackerNews top stories…", flush=True)
    try:
        await guard.acquire()
        raw = await collector.fetch([t.slug for t in topics])
        signals = collector.normalize(raw)
        guard.record_success()
    except Exception as exc:
        guard.record_failure()
        run.status = "failed"
        run.completed_at = datetime.now(timezone.utc)
        log.error("hn_collection_failed", error=str(exc))
        return {}

    print(f"  Fetched {len(raw)} stories → {len(signals)} signals", flush=True)

    # Match and persist
    topic_values: dict[int, list[float]] = {t.id: [] for t in topics}
    stored = 0

    for cs in signals:
        matched = find_matching_topics(cs.topic_name, topics)
        for topic in matched:
            if not math.isfinite(cs.value):
                continue
            sig = Signal(
                topic_id=topic.id,
                source=cs.source,
                signal_type=cs.signal_type,
                value=cs.value,
                raw_data=cs.raw_data,
                timestamp=cs.timestamp,
                collection_run_id=run.id,
            )
            db.add(sig)
            topic_values[topic.id].append(cs.value)
            stored += 1

    run.status = "success"
    run.completed_at = datetime.now(timezone.utc)
    run.signals_collected = stored

    db.add(SourceHealth(
        source="hackernews",
        status="healthy",
        last_success=datetime.now(timezone.utc),
        consecutive_failures=0,
        checked_at=datetime.now(timezone.utc),
    ))

    await db.flush()
    print(f"  Stored {stored} matched signals across topics", flush=True)

    # Print match table
    matched_topics = [(t, topic_values[t.id]) for t in topics if topic_values[t.id]]
    if matched_topics:
        print(f"\n  {'Topic':<28} {'Mentions':>8} {'Avg Score':>10}")
        print("  " + "-" * 50)
        for t, vals in sorted(matched_topics, key=lambda x: -len(x[1])):
            avg = sum(vals) / len(vals)
            print(f"  {t.name:<28} {len(vals):>8}  {avg:>9.1f}")
    else:
        print("  No story-topic matches found (HN stories may not overlap with seed topics today)")

    return topic_values


# ── Scoring ────────────────────────────────────────────────────────────────────

async def score_topics(db, topics: list[Topic], topic_values: dict[int, list[float]]) -> int:
    """Compute OpportunityScore for every topic that has at least one signal."""
    weights = settings.scoring_weights
    now = datetime.now(timezone.utc)

    active = [(t, topic_values[t.id]) for t in topics if topic_values.get(t.id)]
    if not active:
        # No HN matches — assign placeholder scores so the dashboard has rows
        print("  No matched signals; assigning placeholder scores to all topics", flush=True)
        active = [(t, []) for t in topics]

    ids = [t.id for t, _ in active]
    mention_counts = [float(len(vals)) for _, vals in active]
    avg_scores_list = [
        sum(vals) / len(vals) if vals else 0.0
        for _, vals in active
    ]

    # Normalise across the topic cohort
    velocity_norm = percentile_rank(avg_scores_list)
    volume_norm = log_then_percentile(mention_counts)
    accel_norm = percentile_rank(avg_scores_list)  # same proxy for MVP

    scored = 0
    for i, (topic, _) in enumerate(active):
        velocity = velocity_norm[i]
        acceleration = accel_norm[i]
        volume = volume_norm[i]
        components = {
            "trend_velocity": velocity,
            "acceleration": acceleration,
            "volume_significance": volume,
            "anomaly_score": 50.0,       # neutral — no anomaly detection yet
            "sentiment_score": 50.0,     # neutral — no sentiment yet
            "competition_inverse": 50.0, # neutral — no competition data yet
        }
        composite = compute_composite(components, weights)
        growth_class, speed_class = classify_trend(velocity, acceleration)

        topic.growth_class = growth_class
        topic.speed_class = speed_class

        db.add(OpportunityScore(
            topic_id=topic.id,
            composite_score=composite,
            trend_velocity=velocity,
            acceleration=acceleration,
            volume_significance=volume,
            anomaly_score=50.0,
            sentiment_score=50.0,
            competition_inverse=50.0,
            confidence=0.3 if mention_counts[i] > 0 else 0.1,
            source_count=1,
            weights_snapshot=weights,
            scored_at=now,
        ))
        scored += 1

    await db.flush()
    return scored


# ── Main ───────────────────────────────────────────────────────────────────────

async def main() -> None:
    from scripts.seed_topics import seed

    configure_logging("WARNING")  # quiet during run — print() used for user output

    engine = make_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    print("\n═══════════════════════════════════════════")
    print("  Parallax — Manual Collection + Score Run")
    print("═══════════════════════════════════════════")

    # 1. Seed
    print("\n[1/3] Seeding topics…")
    inserted = await seed()
    print(f"  Topics ready (new: {inserted})")

    async with session_factory() as db:
        result = await db.execute(select(Topic).where(Topic.is_active == True))  # noqa: E712
        topics = list(result.scalars().all())
        print(f"  {len(topics)} active topics in DB")

        # 2. Collect
        print("\n[2/3] Running HackerNews collector…")
        topic_values = await run_hn_collection(db, topics)
        await db.commit()

        # 3. Score
        print("\n[3/3] Scoring topics…")
        scored = await score_topics(db, topics, topic_values)
        await db.commit()
        print(f"  Scored {scored} topics")

    await engine.dispose()

    print("\n[✓] Pipeline complete.")
    print("    → API:       http://localhost:8000/api/v1/dashboard")
    print("    → Dashboard: http://localhost:8501")
    print()


if __name__ == "__main__":
    asyncio.run(main())
