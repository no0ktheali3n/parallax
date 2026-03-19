#!/usr/bin/env python3
"""Bootstrap initial topics from data/seed_topics.json into the database."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from parallax.db import Base, make_engine
from parallax.models import Topic
from parallax.utils.logging import configure_logging

log = structlog.get_logger(__name__)

SEED_FILE = Path(__file__).parent.parent / "data" / "seed_topics.json"


async def seed(db_url: str | None = None) -> int:
    engine = make_engine(db_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    data = json.loads(SEED_FILE.read_text())
    inserted = 0

    async with session_factory() as db:
        for item in data["topics"]:
            result = await db.execute(select(Topic).where(Topic.slug == item["slug"]))
            if result.scalar_one_or_none():
                log.debug("topic_exists", slug=item["slug"])
                continue
            db.add(Topic(
                slug=item["slug"],
                name=item["name"],
                category=item.get("category"),
            ))
            inserted += 1
        await db.commit()

    log.info("seed_complete", inserted=inserted, total=len(data["topics"]))
    await engine.dispose()
    return inserted


if __name__ == "__main__":
    configure_logging("INFO")
    asyncio.run(seed())
