"""
ProductHunt collector.

Queries the ProductHunt GraphQL API for recent product launches related to
each tracked topic. Launch velocity and upvote counts are strong signals for
product-market adoption momentum.

Auth:  Developer token (free).
       Set PARALLAX_PRODUCTHUNT_TOKEN in environment.
Rate:  GraphQL-based; no published limit. Max 1 req/2s to be polite.
"""
import math
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal
from parallax.collectors.registry import register
from parallax.config import settings

log = structlog.get_logger(__name__)

_GRAPHQL_URL = "https://api.producthunt.com/v2/api/graphql"

_POSTS_QUERY = """
query TopicPosts($query: String!, $cursor: String) {
  posts(first: 20, after: $cursor, order: VOTES, search: { query: $query }) {
    edges {
      node {
        id
        name
        tagline
        votesCount
        commentsCount
        createdAt
        topics {
          edges {
            node { slug name }
          }
        }
      }
    }
  }
}
"""


@register
class ProductHuntCollector(BaseCollector):
    SOURCE_NAME = "producthunt"
    RATE_LIMIT = 0.5           # 1 req/2s
    DEFAULT_SCHEDULE_MINUTES = 1440  # daily
    REQUIRES_AUTH = True
    TIER = 2

    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        Query ProductHunt for recent launches matching each topic.
        Returns list of {topic_slug, posts: [...]} dicts.
        Skips everything if no token is configured.
        """
        token = settings.producthunt_token
        if not token:
            log.debug("producthunt_token_not_set")
            return []

        results: list[dict] = []
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        async with httpx.AsyncClient(timeout=30.0, headers=headers) as client:
            for topic_slug in topics:
                query = topic_slug.replace("-", " ")
                try:
                    resp = await client.post(
                        _GRAPHQL_URL,
                        json={
                            "query": _POSTS_QUERY,
                            "variables": {"query": query},
                        },
                    )
                    if resp.status_code == 401:
                        log.warning("producthunt_auth_failed")
                        break
                    resp.raise_for_status()
                    data = resp.json()
                    if "errors" in data:
                        log.warning(
                            "producthunt_graphql_error",
                            topic=topic_slug,
                            errors=data["errors"],
                        )
                        continue
                    edges = (
                        data.get("data", {})
                        .get("posts", {})
                        .get("edges", [])
                    )
                    posts = [e["node"] for e in edges if e.get("node")]
                    results.append({"topic_slug": topic_slug, "posts": posts})
                except httpx.HTTPError as exc:
                    log.warning(
                        "producthunt_fetch_error", topic=topic_slug, error=str(exc)
                    )
                    continue

        return results

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """
        Emit two signals per topic:
        - ph_launch_count: number of matching product launches
        - ph_upvote_count: total upvotes across launches (adoption momentum)
        """
        signals: list[CollectedSignal] = []
        now = datetime.now(timezone.utc)

        for entry in raw_data:
            topic_slug = entry.get("topic_slug", "")
            if not topic_slug:
                continue

            posts: list[dict] = entry.get("posts", [])
            topic_name = topic_slug.replace("-", " ").title()

            launch_count = float(len(posts))
            total_votes = 0.0
            for post in posts:
                v = post.get("votesCount", 0) or 0
                if math.isfinite(float(v)):
                    total_votes += float(v)

            # Timestamp from most recent launch
            ts = now
            if posts:
                created = posts[0].get("createdAt", "")
                if created:
                    try:
                        ts = datetime.fromisoformat(
                            created.replace("Z", "+00:00")
                        )
                    except (ValueError, TypeError):
                        ts = now

            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type="ph_launch_count",
                    value=launch_count,
                    timestamp=ts,
                    raw_data={
                        "launch_count": int(launch_count),
                        "total_votes": int(total_votes),
                    },
                )
            )

            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type="ph_upvote_count",
                    value=total_votes,
                    timestamp=ts,
                    raw_data={"launch_count": int(launch_count)},
                )
            )

        return signals
