import math
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal, CollectorError
from parallax.collectors.registry import register
from parallax.config import settings

log = structlog.get_logger(__name__)


@register
class GitHubTrendingCollector(BaseCollector):
    SOURCE_NAME = "github"
    RATE_LIMIT = 1.0  # Conservative: 60 req/hr unauthenticated
    DEFAULT_SCHEDULE_MINUTES = 240
    REQUIRES_AUTH = False  # Token is optional; boosts limit to 5000/hr
    TIER = 1

    BASE_URL = "https://api.github.com"

    async def fetch(self, topics: list[str]) -> list[dict]:
        """Search GitHub repos for each topic slug and return aggregated counts."""
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"

        results: list[dict] = []
        async with httpx.AsyncClient(timeout=30.0, headers=headers) as client:
            for topic_slug in topics:
                query = topic_slug.replace("-", " ")
                try:
                    resp = await client.get(
                        f"{self.BASE_URL}/search/repositories",
                        params={
                            "q": query,
                            "sort": "stars",
                            "order": "desc",
                            "per_page": 10,
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    results.append(
                        {
                            "topic_slug": topic_slug,
                            "total_count": data.get("total_count", 0),
                            "items": data.get("items", []),
                        }
                    )
                except httpx.HTTPError as exc:
                    log.warning(
                        "github_fetch_error", topic=topic_slug, error=str(exc)
                    )
                    continue

        return results

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """Emit star-count and repo-count signals per topic."""
        signals: list[CollectedSignal] = []
        now = datetime.now(timezone.utc)

        for entry in raw_data:
            topic_slug = entry.get("topic_slug", "")
            items: list[dict] = entry.get("items", [])
            total_count: int = entry.get("total_count", 0)

            if not topic_slug:
                continue

            topic_name = topic_slug.replace("-", " ").title()

            # Signal 1: sum of stars across top-10 repos
            stars = sum(r.get("stargazers_count", 0) for r in items)
            star_value = float(stars)
            if not math.isfinite(star_value):
                star_value = 0.0
            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type="github_star_count",
                    value=star_value,
                    timestamp=now,
                    raw_data={"top_repo_count": len(items), "total_count": total_count},
                )
            )

            # Signal 2: total matching repo count (ecosystem size proxy)
            count_value = float(min(total_count, 1_000_000))
            if not math.isfinite(count_value):
                count_value = 0.0
            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type="github_repo_count",
                    value=count_value,
                    timestamp=now,
                    raw_data={"total_count": total_count},
                )
            )

        return signals
