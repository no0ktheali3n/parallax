"""
NPM download statistics collector.

Uses the public NPM registry API to fetch monthly download counts for
packages associated with each tracked topic. Download velocity is a strong
proxy for developer adoption of a technology.

Auth:  None required
Rate:  No published limit; be polite — max 1 req/s
"""
import math
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal, CollectorError
from parallax.collectors.registry import register

log = structlog.get_logger(__name__)

NPM_DOWNLOADS_URL = "https://api.npmjs.org/downloads/range/last-month"

# Maps topic slugs to the most representative NPM package(s).
# The download counts are summed across all packages in a list.
TOPIC_PACKAGES: dict[str, list[str]] = {
    "typescript":       ["typescript"],
    "webassembly":      ["@webassembly/wasm-opt"],
    "llm-agents":       ["langchain", "@langchain/core"],
    "rag-systems":      ["@langchain/community", "llamaindex"],
    "mlops":            ["mlflow"],
    "devops":           ["pm2", "nodemon"],
    "data-engineering": ["apache-arrow"],
    "kubernetes":       ["@kubernetes/client-node"],
    "rust":             [],          # no meaningful npm package
    "python":           [],          # no meaningful npm package
    "open-source-ai":   ["transformers.js"],
    "developer-tools":  ["vite", "esbuild"],
    "startup":          [],
    "privacy":          ["openpgp"],
    "robotics":         ["rclnodejs"],
}


@register
class NpmStatsCollector(BaseCollector):
    SOURCE_NAME = "npm"
    RATE_LIMIT = 1.0
    DEFAULT_SCHEDULE_MINUTES = 1440  # daily
    REQUIRES_AUTH = False
    TIER = 2

    def _packages_for(self, topic_slug: str) -> list[str]:
        """
        Return the packages to query for a given topic slug.
        Falls back to the slug itself if not in the map.
        """
        if topic_slug in TOPIC_PACKAGES:
            return TOPIC_PACKAGES[topic_slug]
        # Fallback: try slug as package name directly
        return [topic_slug]

    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        Fetch last-month download counts for all packages mapped to each topic.
        Returns list of {topic_slug, package, downloads_data} dicts.
        """
        results: list[dict] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            for topic_slug in topics:
                packages = self._packages_for(topic_slug)
                if not packages:
                    continue

                for package in packages:
                    try:
                        resp = await client.get(f"{NPM_DOWNLOADS_URL}/{package}")
                        if resp.status_code == 404:
                            log.debug("npm_package_not_found", package=package)
                            continue
                        resp.raise_for_status()
                        results.append(
                            {
                                "topic_slug": topic_slug,
                                "package": package,
                                "data": resp.json(),
                            }
                        )
                    except httpx.HTTPError as exc:
                        log.warning(
                            "npm_fetch_error", package=package, error=str(exc)
                        )
                        continue

        return results

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """
        Aggregate downloads across all packages for a topic.
        Emit one signal per topic with total monthly downloads.
        """
        # Aggregate by topic_slug
        totals: dict[str, dict] = {}

        for entry in raw_data:
            topic_slug = entry.get("topic_slug", "")
            if not topic_slug:
                continue

            data = entry.get("data", {})
            daily_downloads: list[dict] = data.get("downloads", [])
            total = sum(d.get("downloads", 0) for d in daily_downloads)

            if not math.isfinite(float(total)):
                total = 0

            if topic_slug not in totals:
                totals[topic_slug] = {
                    "total_downloads": 0,
                    "packages": [],
                    "end_date": data.get("end", ""),
                }
            totals[topic_slug]["total_downloads"] += total
            totals[topic_slug]["packages"].append(entry.get("package", ""))

        signals: list[CollectedSignal] = []
        for topic_slug, agg in totals.items():
            value = float(agg["total_downloads"])
            if not math.isfinite(value):
                value = 0.0

            end_date = agg.get("end_date", "")
            try:
                ts = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                ts = datetime.now(timezone.utc)

            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_slug.replace("-", " ").title(),
                    source=self.SOURCE_NAME,
                    signal_type="npm_monthly_downloads",
                    value=value,
                    timestamp=ts,
                    raw_data={
                        "packages": agg["packages"],
                        "total_downloads": agg["total_downloads"],
                    },
                )
            )

        return signals
