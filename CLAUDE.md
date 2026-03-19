# PARALLAX — Market Intelligence & Opportunity Identification Platform

## Project Spec

Full implementation spec: `plans/MARKET_INTEL_PLAN.md`
**Always read the relevant section before starting any task.**

## Project Overview

Market intelligence platform that ingests data from 25+ free/open APIs, normalizes signals into a composite scoring model, identifies market opportunities (high demand + low competition), and surfaces them on a filterable dashboard. Local-first, scale-ready.

## Tech Stack

- **Runtime**: Python 3.12+, managed with `uv`
- **Web Framework**: FastAPI (async-first)
- **ORM**: SQLAlchemy 2.0 (`mapped_column` style)
- **Migrations**: Alembic
- **HTTP Client**: httpx (async)
- **Scheduler**: APScheduler 4.0+
- **Retry**: tenacity (exponential backoff + jitter)
- **Circuit Breaker**: pybreaker
- **Rate Limiting**: aiolimiter
- **Analysis**: statsmodels, PyOD, vaderSentiment
- **Dashboard (MVP)**: Streamlit
- **Testing**: pytest + pytest-asyncio
- **Logging**: structlog

## Coding Rules

1. Follow the directory structure in `plans/MARKET_INTEL_PLAN.md` Section 2 exactly.
2. All SQLAlchemy models must work on both SQLite and PostgreSQL — no DB-specific features. No `AUTOINCREMENT`, no SQLite date functions. Use `func.now()`.
3. Every collector subclasses `BaseCollector` (see Section 4) and uses the `@register` decorator.
4. All async HTTP via `httpx`, never `requests`.
5. Pydantic v2 throughout. Type hints on everything. No `Any` unless truly unavoidable.
6. No `print()` — use `structlog` for all logging.
7. Tests must pass before moving to the next task in the phase.
8. Use `mapped_column()` style for all SQLAlchemy models, not legacy `Column()`.
9. All timestamps are timezone-aware UTC (`datetime` with `timezone.utc`).
10. JSON columns use `mapped_column(JSON)` — works as TEXT in SQLite, native JSONB in PostgreSQL.
11. Database URL is configured via `PARALLAX_DATABASE_URL` env var, defaulting to local SQLite.
12. Config uses Pydantic Settings with `PARALLAX_` env prefix.

## Collector Contract

Every collector's `normalize()` method must guarantee:
- Returns `list[CollectedSignal]` (never crashes on empty input)
- All signals have non-empty `source`, `signal_type`, `topic_slug`
- `value` is always a finite float (no NaN, no inf)
- `timestamp` is timezone-aware UTC

## Build Phases

See Section 12 of `plans/MARKET_INTEL_PLAN.md` for detailed phased build order.

- **Phase 1** (Foundation): Project setup, models, 3 collectors, basic scoring, Streamlit table
- **Phase 2** (Signal Depth): Full MVP source coverage, cross-validation, confidence scores
- **Phase 3** (Calibration + Prod Frontend): Autoresearch-style weight calibration, Tremor dashboard
- **Phase 4** (Scale): Multi-user auth, premium APIs, Redis, Celery, Kubernetes

## Key Architectural Decisions

- Scoring is a **weighted composite function**, not an ML model. Weights are config-driven and calibrated via a mutation loop (Phase 3).
- **Cross-validation confidence** (concordance across independent sources) is the primary signal quality indicator.
- **Circuit breakers** (pybreaker) per API source, not global. Fail after 5 failures, reset after 60 seconds.
- **APScheduler** runs in-process with SQLAlchemy job persistence. No external queue needed for MVP.
- **Alembic migrations from day one**, even on SQLite.

