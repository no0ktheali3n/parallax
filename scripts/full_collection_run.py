#!/usr/bin/env python3
"""
Full multi-source collection + scoring pipeline.

Runs all available collectors in sequence, stores signals, then scores
every topic using build_component_scores (trend, anomaly, sentiment, volume)
and cross-source confidence. Prints top 10 results.
"""
import asyncio
import math
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from parallax.analysis.classifier import classify_trend
from parallax.analysis.cross_validator import compute_confidence
from parallax.analysis.scorer import build_component_scores, compute_composite
from parallax.config import settings
from parallax.db import Base, make_engine
from parallax.models import CollectionRun, OpportunityScore, Signal, SourceHealth, Topic
from parallax.utils.logging import configure_logging

log = structlog.get_logger(__name__)

# ── Helpers ────────────────────────────────────────────────────────────────────

def _tick(label: str):
    print(f"\n  ⟳  {label}", flush=True)

def _ok(msg: str):
    print(f"     ✓  {msg}", flush=True)

def _skip(msg: str):
    print(f"     –  {msg}", flush=True)

def _warn(msg: str):
    print(f"     ⚠  {msg}", flush=True)


async def _store_signals(
    db,
    signals,
    topic_by_slug: dict[str, Topic],
    source: str,
    run_id: int,
    topic_signal_values: dict[int, dict[str, list[float]]],
    topic_texts: dict[int, list[str]],
) -> int:
    """Persist CollectedSignal list; return count stored."""
    stored = 0
    for cs in signals:
        topic = topic_by_slug.get(cs.topic_slug)
        if topic is None:
            continue
        if not math.isfinite(cs.value):
            continue

        db.add(Signal(
            topic_id=topic.id,
            source=cs.source,
            signal_type=cs.signal_type,
            value=cs.value,
            raw_data=cs.raw_data,
            timestamp=cs.timestamp,
            collection_run_id=run_id,
        ))
        topic_signal_values[topic.id][cs.source].append(cs.value)
        stored += 1

        # Extract text for sentiment analysis
        if cs.raw_data:
            for key in ("title", "titles", "headline", "text"):
                val = cs.raw_data.get(key)
                if isinstance(val, str) and val.strip():
                    topic_texts[topic.id].append(val)
                elif isinstance(val, list):
                    topic_texts[topic.id].extend(v for v in val if isinstance(v, str) and v.strip())

    await db.flush()
    return stored


async def _run_collector(name: str, collector, topics: list[str], db,
                          topic_by_slug, run_id_map,
                          topic_signal_values, topic_texts) -> int:
    """Run a single collector end-to-end; return signals stored."""
    t0 = time.monotonic()
    run = CollectionRun(
        source=name, status="running", started_at=datetime.now(timezone.utc)
    )
    db.add(run)
    await db.flush()
    run_id_map[name] = run.id

    try:
        raw = await collector.fetch(topics)
        signals = collector.normalize(raw)
    except Exception as exc:
        run.status = "failed"
        run.completed_at = datetime.now(timezone.utc)
        run.errors = {"error": str(exc)}
        db.add(SourceHealth(
            source=name, status="down", last_failure=datetime.now(timezone.utc),
            consecutive_failures=1, checked_at=datetime.now(timezone.utc),
        ))
        await db.flush()
        _warn(f"{name}: {exc}")
        return 0

    stored = await _store_signals(
        db, signals, topic_by_slug, name, run.id,
        topic_signal_values, topic_texts
    )

    ms = int((time.monotonic() - t0) * 1000)
    run.status = "success"
    run.completed_at = datetime.now(timezone.utc)
    run.signals_collected = stored
    db.add(SourceHealth(
        source=name, status="healthy",
        last_success=datetime.now(timezone.utc),
        consecutive_failures=0, avg_response_ms=float(ms),
        checked_at=datetime.now(timezone.utc),
    ))
    await db.flush()
    _ok(f"{name}: {len(raw)} raw → {len(signals)} signals → {stored} stored  ({ms} ms)")
    return stored


# ── Scoring ────────────────────────────────────────────────────────────────────

async def score_all_topics(
    db,
    topics: list[Topic],
    topic_signal_values: dict[int, dict[str, list[float]]],
    topic_texts: dict[int, list[str]],
) -> list[dict]:
    """Score every topic; return list of result dicts."""
    weights = settings.scoring_weights
    now = datetime.now(timezone.utc)
    results = []

    # Gather full signal history from DB for each topic (prior runs + this run)
    for topic in topics:
        history_q = await db.execute(
            select(Signal.value, Signal.source)
            .where(Signal.topic_id == topic.id)
            .order_by(Signal.timestamp.asc())
        )
        all_rows = history_q.all()

        # Aggregate: all values for build_component_scores
        all_values = [r.value for r in all_rows]

        # Per-source value lists for confidence
        source_history: dict[str, list[float]] = defaultdict(list)
        for r in all_rows:
            source_history[r.source].append(r.value)

        # Also include fresh values from this run
        for src, vals in topic_signal_values.get(topic.id, {}).items():
            for v in vals:
                if v not in source_history[src]:  # avoid double-counting
                    source_history[src].append(v)

        texts = topic_texts.get(topic.id, [])
        source_count = len([s for s in source_history if source_history[s]])

        components = build_component_scores(
            signal_history=all_values,
            texts=texts,
            competition_inverse=50.0,  # placeholder until competition collector added
        )
        composite = compute_composite(components, weights)
        confidence = compute_confidence(dict(source_history), min_sources=2)
        growth_class, speed_class = classify_trend(
            components["trend_velocity"], components["acceleration"]
        )

        topic.growth_class = growth_class
        topic.speed_class = speed_class
        topic.last_updated = now

        db.add(OpportunityScore(
            topic_id=topic.id,
            composite_score=composite,
            trend_velocity=components["trend_velocity"],
            acceleration=components["acceleration"],
            volume_significance=components["volume_significance"],
            anomaly_score=components["anomaly_score"],
            sentiment_score=components["sentiment_score"],
            competition_inverse=components["competition_inverse"],
            confidence=confidence,
            source_count=source_count,
            weights_snapshot=weights,
            scored_at=now,
        ))
        results.append({
            "topic": topic,
            "composite": composite,
            "confidence": confidence,
            "components": components,
            "source_count": source_count,
            "growth_class": growth_class,
            "speed_class": speed_class,
            "signal_count": len(all_values),
        })

    await db.flush()
    return results


# ── Main ───────────────────────────────────────────────────────────────────────

async def main() -> None:
    from scripts.seed_topics import seed

    configure_logging("ERROR")  # suppress noise; we use print()

    engine = make_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    print("\n╔══════════════════════════════════════════════════╗")
    print("║   Parallax — Full Multi-Source Collection Run   ║")
    print("╚══════════════════════════════════════════════════╝")

    # ── 1. Seed ─────────────────────────────────────────────────────────────────
    print("\n[1/3] Seeding topics…")
    inserted = await seed()
    print(f"      Topics ready (new: {inserted})")

    async with session_factory() as db:
        topics_q = await db.execute(
            select(Topic).where(Topic.is_active == True)  # noqa: E712
        )
        topics: list[Topic] = list(topics_q.scalars().all())
        topic_by_slug: dict[str, Topic] = {t.slug: t for t in topics}
        topic_slugs = [t.slug for t in topics]
        print(f"      {len(topics)} active topics")

        # Per-topic, per-source signal values collected this run
        topic_signal_values: dict[int, dict[str, list[float]]] = {
            t.id: defaultdict(list) for t in topics
        }
        topic_texts: dict[int, list[str]] = defaultdict(list)
        run_id_map: dict[str, int] = {}

        # ── 2. Collect ───────────────────────────────────────────────────────────
        print("\n[2/3] Running collectors…")

        # HackerNews
        _tick("HackerNews")
        from parallax.collectors.hackernews import HackerNewsCollector
        await _run_collector(
            "hackernews", HackerNewsCollector(), topic_slugs, db,
            topic_by_slug, run_id_map, topic_signal_values, topic_texts
        )

        # GitHub Trending
        _tick("GitHub Trending")
        from parallax.collectors.github_trending import GitHubTrendingCollector
        await _run_collector(
            "github", GitHubTrendingCollector(), topic_slugs, db,
            topic_by_slug, run_id_map, topic_signal_values, topic_texts
        )

        # Google Trends (pytrends)
        _tick("Google Trends")
        from parallax.collectors.pytrends import PyTrendsCollector
        await _run_collector(
            "pytrends", PyTrendsCollector(), topic_slugs, db,
            topic_by_slug, run_id_map, topic_signal_values, topic_texts
        )

        # NPM Downloads
        _tick("NPM Stats")
        from parallax.collectors.npm_stats import NpmStatsCollector
        await _run_collector(
            "npm", NpmStatsCollector(), topic_slugs, db,
            topic_by_slug, run_id_map, topic_signal_values, topic_texts
        )

        # PyPI Downloads
        _tick("PyPI Stats")
        from parallax.collectors.pypi_stats import PypiStatsCollector
        await _run_collector(
            "pypi_stats", PypiStatsCollector(), topic_slugs, db,
            topic_by_slug, run_id_map, topic_signal_values, topic_texts
        )

        # Reddit
        _tick("Reddit")
        from parallax.collectors.reddit import RedditCollector
        await _run_collector(
            "reddit", RedditCollector(), topic_slugs, db,
            topic_by_slug, run_id_map, topic_signal_values, topic_texts
        )

        # NewsAPI
        if settings.newsapi_key:
            _tick("NewsAPI")
            from parallax.collectors.newsapi import NewsAPICollector
            await _run_collector(
                "newsapi", NewsAPICollector(), topic_slugs, db,
                topic_by_slug, run_id_map, topic_signal_values, topic_texts
            )
        else:
            _skip("NewsAPI — PARALLAX_NEWSAPI_KEY not set")

        # ProductHunt
        if settings.producthunt_token:
            _tick("ProductHunt")
            from parallax.collectors.producthunt import ProductHuntCollector
            await _run_collector(
                "producthunt", ProductHuntCollector(), topic_slugs, db,
                topic_by_slug, run_id_map, topic_signal_values, topic_texts
            )
        else:
            _skip("ProductHunt — PARALLAX_PRODUCTHUNT_TOKEN not set")

        # FRED (macro — may not match tech topics)
        if settings.fred_api_key:
            _tick("FRED")
            from parallax.collectors.fred import FredCollector
            await _run_collector(
                "fred", FredCollector(), topic_slugs, db,
                topic_by_slug, run_id_map, topic_signal_values, topic_texts
            )
        else:
            _skip("FRED — PARALLAX_FRED_API_KEY not set")

        # BLS (macro — may not match tech topics)
        if settings.bls_api_key:
            _tick("BLS")
            from parallax.collectors.bls import BLSCollector
            await _run_collector(
                "bls", BLSCollector(), [], db,
                topic_by_slug, run_id_map, topic_signal_values, topic_texts
            )
        else:
            _skip("BLS — PARALLAX_BLS_API_KEY not set")

        await db.commit()

        # Tally
        total_new = sum(
            sum(len(v) for v in per_source.values())
            for per_source in topic_signal_values.values()
        )
        sources_fired = len([k for k in run_id_map])
        print(f"\n      {sources_fired} collectors ran → {total_new} new signals this run")

        # ── 3. Score ─────────────────────────────────────────────────────────────
        print("\n[3/3] Scoring topics with build_component_scores…")
        results = await score_all_topics(
            db, topics, topic_signal_values, topic_texts
        )
        await db.commit()
        print(f"      {len(results)} topics scored")

    await engine.dispose()

    # ── Results ───────────────────────────────────────────────────────────────
    results.sort(key=lambda r: r["composite"], reverse=True)
    top10 = results[:10]

    print("\n╔══════════════════════════════════════════════════════════════════════════════════╗")
    print("║                          TOP 10 MARKET OPPORTUNITIES                            ║")
    print("╠══════════════════════════════════════════════════════════════════════════════════╣")
    print(f"  {'#':<3} {'Topic':<22} {'Score':>6} {'Conf':>6} {'Srcs':>5} {'Signals':>8}  {'Velocity':>9} {'Sentiment':>9}  {'Class'}")
    print("  " + "─" * 80)
    for i, r in enumerate(top10, 1):
        t = r["topic"]
        c = r["components"]
        print(
            f"  {i:<3} {t.name:<22} {r['composite']:>6.1f} {r['confidence']:>6.2f}"
            f" {r['source_count']:>5} {r['signal_count']:>8}"
            f"  {c['trend_velocity']:>9.1f} {c['sentiment_score']:>9.1f}"
            f"  {r['growth_class']}"
        )
    print("  " + "─" * 80)
    print(f"\n  Columns: Score=composite(0-100)  Conf=cross-source confidence(0-1)")
    print(f"  Srcs=distinct sources  Velocity/Sentiment=component scores(0-100)\n")

    # ── Component breakdown for #1 ────────────────────────────────────────────
    if top10:
        best = top10[0]
        t = best["topic"]
        c = best["components"]
        print(f"  Component breakdown for #{1}: {t.name}")
        print(f"  ┌─────────────────────────────┐")
        for k, v in c.items():
            bar = "█" * int(v / 5) + "░" * (20 - int(v / 5))
            print(f"  │ {k:<22} {v:>5.1f}  {bar} │")
        print(f"  └─────────────────────────────┘")

    print("\n[✓] Pipeline complete.")
    print("    → API:       http://localhost:8000/api/v1/dashboard")
    print("    → Dashboard: http://localhost:8501\n")


if __name__ == "__main__":
    asyncio.run(main())
