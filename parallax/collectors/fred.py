"""
FRED (Federal Reserve Economic Data) collector.

Fetches key economic indicator series from the St. Louis Fed API.
Maps each series to a canonical topic slug for downstream scoring.

Auth:  free API key at https://fred.stlouisfed.org/docs/api/api_key.html
       Set PARALLAX_FRED_API_KEY. Without a key the collector skips all fetches.
Rate:  120 req/min
"""
import math
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal, CollectorError
from parallax.collectors.registry import register
from parallax.config import settings

log = structlog.get_logger(__name__)

BASE_URL = "https://api.stlouisfed.org/fred/series/observations"

# (series_id, topic_slug, topic_name, category)
FRED_SERIES: list[tuple[str, str, str, str]] = [
    ("GDP",       "gdp-growth",            "US GDP",                       "enterprise"),
    ("CPIAUCSL",  "inflation",             "Consumer Price Index",          "fintech"),
    ("UNRATE",    "unemployment",          "Unemployment Rate",             "enterprise"),
    ("FEDFUNDS",  "interest-rates",        "Federal Funds Rate",            "fintech"),
    ("HOUST",     "housing-starts",        "Housing Starts",                "consumer"),
    ("RSXFS",     "retail-sales",          "Advance Retail Sales",          "consumer"),
    ("INDPRO",    "industrial-production", "Industrial Production Index",   "enterprise"),
    ("VIXCLS",    "market-volatility",     "CBOE Volatility Index",         "fintech"),
]


@register
class FredCollector(BaseCollector):
    SOURCE_NAME = "fred"
    RATE_LIMIT = 2.0           # conservative vs. 120/min limit
    DEFAULT_SCHEDULE_MINUTES = 1440  # daily
    REQUIRES_AUTH = True
    TIER = 1

    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        Fetch the latest single observation for each configured FRED series.
        Returns [] immediately if no API key is set.
        """
        api_key = settings.fred_api_key
        if not api_key:
            log.warning("fred_no_api_key", msg="Set PARALLAX_FRED_API_KEY to enable FRED collection")
            return []

        results: list[dict] = []
        async with httpx.AsyncClient(timeout=30.0) as client:
            for series_id, topic_slug, topic_name, category in FRED_SERIES:
                try:
                    resp = await client.get(
                        BASE_URL,
                        params={
                            "series_id": series_id,
                            "api_key": api_key,
                            "file_type": "json",
                            "sort_order": "desc",
                            "limit": 1,
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    observations = data.get("observations", [])
                    if observations:
                        results.append(
                            {
                                "series_id": series_id,
                                "topic_slug": topic_slug,
                                "topic_name": topic_name,
                                "category": category,
                                "observation": observations[0],
                            }
                        )
                except httpx.HTTPError as exc:
                    log.warning("fred_fetch_error", series=series_id, error=str(exc))
                    continue

        return results

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """Emit one signal per FRED series with the latest observed value."""
        signals: list[CollectedSignal] = []

        for entry in raw_data:
            obs = entry.get("observation", {})
            raw_value = obs.get("value", ".")

            # FRED uses "." for missing/unavailable observations
            if raw_value == "." or raw_value is None:
                continue

            try:
                value = float(raw_value)
            except (ValueError, TypeError):
                continue

            if not math.isfinite(value):
                continue

            date_str = obs.get("date", "")
            try:
                ts = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                ts = datetime.now(timezone.utc)

            signals.append(
                CollectedSignal(
                    topic_slug=entry["topic_slug"],
                    topic_name=entry["topic_name"],
                    source=self.SOURCE_NAME,
                    signal_type="fred_economic_index",
                    value=value,
                    timestamp=ts,
                    category=entry.get("category"),
                    raw_data={
                        "series_id": entry["series_id"],
                        "date": date_str,
                        "raw_value": raw_value,
                    },
                )
            )

        return signals
