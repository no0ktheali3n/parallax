import math
import re
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal, CollectorError
from parallax.collectors.registry import register

log = structlog.get_logger(__name__)


@register
class HackerNewsCollector(BaseCollector):
    SOURCE_NAME = "hackernews"
    RATE_LIMIT = 5.0
    DEFAULT_SCHEDULE_MINUTES = 120
    REQUIRES_AUTH = False
    TIER = 1

    BASE_URL = "https://hacker-news.firebaseio.com/v0"

    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        Fetch top 200 stories from HN and retrieve their details.
        Topic matching is handled downstream by the orchestrator.
        """
        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                resp = await client.get(f"{self.BASE_URL}/topstories.json")
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise CollectorError(f"Failed to fetch HN top stories: {exc}") from exc

            story_ids = resp.json()[:200]
            stories: list[dict] = []

            for chunk_start in range(0, len(story_ids), 20):
                chunk = story_ids[chunk_start : chunk_start + 20]
                for sid in chunk:
                    try:
                        r = await client.get(f"{self.BASE_URL}/item/{sid}.json")
                        r.raise_for_status()
                        story = r.json()
                        if story and story.get("title"):
                            stories.append(story)
                    except httpx.HTTPError:
                        continue

        return stories

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """Produce one CollectedSignal per story with the story score as value."""
        signals: list[CollectedSignal] = []

        for story in raw_data:
            title = story.get("title", "")
            if not title:
                continue

            raw_value = story.get("score", 0)
            value = float(raw_value) if raw_value is not None else 0.0
            if not math.isfinite(value):
                value = 0.0

            ts_epoch = story.get("time", 0)
            timestamp = datetime.fromtimestamp(
                ts_epoch if ts_epoch else 0, tz=timezone.utc
            )

            signals.append(
                CollectedSignal(
                    topic_slug=self._slugify(title),
                    topic_name=title,
                    source=self.SOURCE_NAME,
                    signal_type="hn_story_score",
                    value=value,
                    timestamp=timestamp,
                    raw_data={
                        "id": story.get("id"),
                        "url": story.get("url"),
                        "descendants": story.get("descendants", 0),
                        "by": story.get("by"),
                    },
                )
            )

        return signals

    @staticmethod
    def _slugify(text: str) -> str:
        """Basic slug from story title. Orchestrator handles proper topic matching."""
        text = re.sub(r"[^\w\s-]", "", text.lower().strip())
        slug = re.sub(r"[\s_]+", "-", text)
        return slug[:100] if slug else "unknown"
