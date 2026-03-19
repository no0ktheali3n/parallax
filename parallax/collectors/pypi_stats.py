"""
PyPI download statistics collector.

Uses the pypistats.org public API to fetch recent download counts for
Python packages associated with each tracked topic.

Auth:  None required
Rate:  No published limit; be polite — max 1 req/s
"""
import math
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal
from parallax.collectors.registry import register

log = structlog.get_logger(__name__)

PYPISTATS_URL = "https://pypistats.org/api/packages/{package}/recent"

# Maps topic slugs to representative PyPI package(s).
# Download counts are summed across all packages in the list.
TOPIC_PACKAGES: dict[str, list[str]] = {
    "llm-agents":       ["langchain", "langchain-core", "langchain-community"],
    "rag-systems":      ["llama-index", "langchain-community"],
    "mlops":            ["mlflow", "prefect", "dvc"],
    "devops":           ["ansible", "fabric"],
    "data-engineering": ["apache-airflow", "dbt-core", "great-expectations"],
    "kubernetes":       ["kubernetes", "kopf"],
    "rust":             [],        # no python package for "rust"
    "python":           [],        # too generic — skipped
    "typescript":       [],        # no python package
    "webassembly":      ["wasmtime"],
    "open-source-ai":   ["transformers", "diffusers"],
    "developer-tools":  ["black", "ruff", "mypy"],
    "startup":          [],
    "privacy":          ["cryptography", "pynacl"],
    "robotics":         ["rclpy"],
}


@register
class PypiStatsCollector(BaseCollector):
    SOURCE_NAME = "pypi_stats"
    RATE_LIMIT = 1.0
    DEFAULT_SCHEDULE_MINUTES = 1440  # daily
    REQUIRES_AUTH = False
    TIER = 2

    def _packages_for(self, topic_slug: str) -> list[str]:
        """Return packages to query for a topic; falls back to slug itself."""
        if topic_slug in TOPIC_PACKAGES:
            return TOPIC_PACKAGES[topic_slug]
        return [topic_slug]

    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        Fetch last-month download counts for packages mapped to each topic.
        Returns list of {topic_slug, package, data} dicts.
        """
        results: list[dict] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            for topic_slug in topics:
                packages = self._packages_for(topic_slug)
                if not packages:
                    continue

                for package in packages:
                    url = PYPISTATS_URL.format(package=package)
                    try:
                        resp = await client.get(url)
                        if resp.status_code == 404:
                            log.debug("pypi_package_not_found", package=package)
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
                        log.warning("pypi_fetch_error", package=package, error=str(exc))
                        continue

        return results

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """
        Aggregate monthly downloads across all packages for a topic.
        Emit one signal per topic: pypi_monthly_downloads.
        """
        totals: dict[str, dict] = {}

        for entry in raw_data:
            topic_slug = entry.get("topic_slug", "")
            if not topic_slug:
                continue

            data = entry.get("data", {})
            # pypistats returns: {"data": {"last_month": N, ...}, "package": "...", ...}
            inner = data.get("data", {})
            downloads = inner.get("last_month", 0) or 0

            if not math.isfinite(float(downloads)):
                downloads = 0

            if topic_slug not in totals:
                totals[topic_slug] = {"total": 0, "packages": []}
            totals[topic_slug]["total"] += int(downloads)
            totals[topic_slug]["packages"].append(entry.get("package", ""))

        signals: list[CollectedSignal] = []
        now = datetime.now(timezone.utc)

        for topic_slug, agg in totals.items():
            value = float(agg["total"])
            if not math.isfinite(value):
                value = 0.0

            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_slug.replace("-", " ").title(),
                    source=self.SOURCE_NAME,
                    signal_type="pypi_monthly_downloads",
                    value=value,
                    timestamp=now,
                    raw_data={
                        "packages": agg["packages"],
                        "total_downloads": agg["total"],
                    },
                )
            )

        return signals
