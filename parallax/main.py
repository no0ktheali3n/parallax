from contextlib import asynccontextmanager, AsyncExitStack

import structlog
from fastapi import FastAPI

from parallax.config import settings
from parallax.db import Base, engine
from parallax.utils.logging import configure_logging

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(settings.log_level)
    log.info("parallax_startup", database_url=settings.database_url)

    # Ensure tables exist (idempotent; Alembic handles schema changes in prod)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Import all models to register them on metadata
    import parallax.models  # noqa: F401

    # Start scheduler inside an exit stack so it stays alive for the full lifespan
    async with AsyncExitStack() as stack:
        if settings.enable_scheduler:
            from parallax.scheduler import create_scheduler, register_collection_jobs
            scheduler = create_scheduler()
            await stack.enter_async_context(scheduler)
            await register_collection_jobs(scheduler)
            await scheduler.start_in_background()
            log.info("scheduler_started")

        yield

        log.info("parallax_shutdown")

    await engine.dispose()


app = FastAPI(
    title="Parallax Market Intelligence",
    version="0.1.0",
    description="Market opportunity identification platform",
    lifespan=lifespan,
)

# ── Routers ────────────────────────────────────────────────────────────────────
from parallax.api.dashboard import router as dashboard_router  # noqa: E402
from parallax.api.topics import router as topics_router  # noqa: E402
from parallax.api.scores import router as scores_router  # noqa: E402
from parallax.api.trends import router as trends_router  # noqa: E402
from parallax.api.sources import router as sources_router  # noqa: E402

app.include_router(dashboard_router, prefix="/api/v1")
app.include_router(topics_router, prefix="/api/v1")
app.include_router(scores_router, prefix="/api/v1")
app.include_router(trends_router, prefix="/api/v1")
app.include_router(sources_router, prefix="/api/v1")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
