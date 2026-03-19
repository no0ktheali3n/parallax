"""
NewsAPI collector.

Searches NewsAPI for recent articles mentioning each tracked topic and
emits headline volume + source diversity as media-coverage signals.

Auth:  Free dev API key required (100 req/day)
       Set PARALLAX_NEWSAPI_KEY in environment.
Rate:  Conservative — 1 req/2s to stay within free tier
"""
import math
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal
from parallax.collectors.registry import register
from parallax.config import settings

log = structlog.get_logger(__name__)

_EVERYTHING_URL = "https://newsapi.org/v2/everything"


@register
class NewsAPICollector(BaseCollector):
    SOURCE_NAME = "newsapi"
    RATE_LIMIT = 0.5           # 1 req/2s
    DEFAULT_SCHEDULE_MINUTES = 360  # every 6 hours
    REQUIRES_AUTH = True
    TIER = 2

    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        Fetch recent news articles for each topic.
        Returns list of {topic_slug, articles: [...]} dicts.
        Skips topics if API key is not configured.
        """
        if not settings.newsapi_key:
            log.debug("newsapi_key_not_set")
            return []

        results: list[dict] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            for topic_slug in topics:
                query = topic_slug.replace("-", " ")
                try:
                    resp = await client.get(
                        _EVERYTHING_URL,
                        params={
                            "q": query,
                            "sortBy": "publishedAt",
                            "pageSize": 100,
                            "language": "en",
                            "apiKey": settings.newsapi_key,
                        },
                    )
                    if resp.status_code == 401:
                        log.warning("newsapi_auth_failed")
                        break
                    if resp.status_code == 429:
                        log.warning("newsapi_rate_limited")
                        break
                    resp.raise_for_status()
                    data = resp.json()
                    articles = data.get("articles", [])
                    results.append(
                        {
                            "topic_slug": topic_slug,
                            "articles": articles,
                            "total_results": data.get("totalResults", len(articles)),
                        }
                    )
                except httpx.HTTPError as exc:
                    log.warning("newsapi_fetch_error", topic=topic_slug, error=str(exc))
                    continue

        return results

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """
        Emit two signals per topic:
        - newsapi_article_count: number of articles (headline volume)
        - newsapi_source_count: number of distinct news sources (coverage breadth)
        """
        signals: list[CollectedSignal] = []
        now = datetime.now(timezone.utc)

        for entry in raw_data:
            topic_slug = entry.get("topic_slug", "")
            if not topic_slug:
                continue

            articles: list[dict] = entry.get("articles", [])
            topic_name = topic_slug.replace("-", " ").title()

            article_count = float(len(articles))
            sources = {
                a.get("source", {}).get("name", "")
                for a in articles
                if a.get("source", {}).get("name")
            }
            source_count = float(len(sources))

            if not math.isfinite(article_count):
                article_count = 0.0
            if not math.isfinite(source_count):
                source_count = 0.0

            # Timestamp from most recent article
            ts = now
            if articles:
                published = articles[0].get("publishedAt", "")
                if published:
                    try:
                        ts = datetime.fromisoformat(
                            published.replace("Z", "+00:00")
                        )
                    except (ValueError, TypeError):
                        ts = now

            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type="newsapi_article_count",
                    value=article_count,
                    timestamp=ts,
                    raw_data={
                        "article_count": int(article_count),
                        "source_count": int(source_count),
                        "total_results": entry.get("total_results", int(article_count)),
                    },
                )
            )

            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type="newsapi_source_count",
                    value=source_count,
                    timestamp=ts,
                    raw_data={"sources": sorted(sources)},
                )
            )

        return signals
