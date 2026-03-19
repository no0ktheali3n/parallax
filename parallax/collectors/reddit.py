"""
Reddit collector.

Searches Reddit for each tracked topic and aggregates post volume and
engagement (upvote scores + comment counts) as demand-signal proxies.

Auth:  Uses the public JSON API with a descriptive User-Agent — no OAuth key
       required for read-only search at low volume.
       Set PARALLAX_REDDIT_CLIENT_ID / _SECRET to enable OAuth for higher limits.
Rate:  100 req/min (OAuth); ~1 req/s recommended without OAuth
"""
import math
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal, CollectorError
from parallax.collectors.registry import register
from parallax.config import settings

log = structlog.get_logger(__name__)

_USER_AGENT = "parallax-market-intel/0.1 (research bot; contact: dev@parallax.local)"
_SEARCH_URL = "https://www.reddit.com/search.json"
_OAUTH_SEARCH_URL = "https://oauth.reddit.com/search"
_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"


@register
class RedditCollector(BaseCollector):
    SOURCE_NAME = "reddit"
    RATE_LIMIT = 1.0           # 1 req/s without OAuth; 1.67/s with
    DEFAULT_SCHEDULE_MINUTES = 120
    REQUIRES_AUTH = False      # OAuth is optional; public JSON works for MVP
    TIER = 1

    async def _get_oauth_token(self, client: httpx.AsyncClient) -> str | None:
        """Fetch OAuth bearer token if credentials are configured."""
        if not (settings.reddit_client_id and settings.reddit_client_secret):
            return None
        try:
            resp = await client.post(
                _TOKEN_URL,
                data={"grant_type": "client_credentials"},
                auth=(settings.reddit_client_id, settings.reddit_client_secret),
                headers={"User-Agent": _USER_AGENT},
            )
            resp.raise_for_status()
            return resp.json().get("access_token")
        except httpx.HTTPError as exc:
            log.warning("reddit_oauth_failed", error=str(exc))
            return None

    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        For each topic slug, search Reddit (last week, sorted by new, limit 25).
        Returns list of {topic_slug, posts: [...]} dicts.
        """
        results: list[dict] = []
        headers = {"User-Agent": _USER_AGENT}

        async with httpx.AsyncClient(timeout=30.0, headers=headers) as client:
            token = await self._get_oauth_token(client)
            if token:
                headers["Authorization"] = f"bearer {token}"
                search_url = _OAUTH_SEARCH_URL
            else:
                search_url = _SEARCH_URL

            for topic_slug in topics:
                query = topic_slug.replace("-", " ")
                try:
                    resp = await client.get(
                        search_url,
                        params={
                            "q": query,
                            "sort": "new",
                            "t": "week",
                            "limit": 25,
                            "type": "link",
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    posts = [
                        child["data"]
                        for child in data.get("data", {}).get("children", [])
                        if child.get("kind") == "t3"
                    ]
                    results.append({"topic_slug": topic_slug, "posts": posts})
                except httpx.HTTPError as exc:
                    log.warning("reddit_fetch_error", topic=topic_slug, error=str(exc))
                    continue

        return results

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """
        Emit two signals per topic:
        - reddit_post_score: sum of upvote scores (engagement proxy)
        - reddit_comment_count: total comments (discussion depth proxy)
        """
        signals: list[CollectedSignal] = []
        now = datetime.now(timezone.utc)

        for entry in raw_data:
            topic_slug = entry.get("topic_slug", "")
            posts: list[dict] = entry.get("posts", [])

            if not topic_slug:
                continue

            topic_name = topic_slug.replace("-", " ").title()
            total_score = 0.0
            total_comments = 0.0

            for post in posts:
                score = post.get("score", 0) or 0
                comments = post.get("num_comments", 0) or 0
                if math.isfinite(float(score)):
                    total_score += float(score)
                if math.isfinite(float(comments)):
                    total_comments += float(comments)

            # Use most recent post timestamp if available
            ts = now
            if posts:
                created = posts[0].get("created_utc")
                if created:
                    try:
                        ts = datetime.fromtimestamp(float(created), tz=timezone.utc)
                    except (ValueError, OSError):
                        ts = now

            # Signal 1: total upvote score
            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type="reddit_post_score",
                    value=total_score,
                    timestamp=ts,
                    raw_data={
                        "post_count": len(posts),
                        "total_comments": int(total_comments),
                    },
                )
            )

            # Signal 2: total comment count
            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type="reddit_comment_count",
                    value=total_comments,
                    timestamp=ts,
                    raw_data={"post_count": len(posts)},
                )
            )

        return signals
