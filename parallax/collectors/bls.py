"""
BLS (Bureau of Labor Statistics) collector.

Fetches labour-market series via the BLS Public Data API v2.
Series are predefined; topic slugs match scoring model conventions.

Auth:  free registration key at https://data.bls.gov/registrationEngine/
       Set PARALLAX_BLS_API_KEY. Without a key the API still works but limits
       to 25 series / 10 years per query and 25 daily requests.
Rate:  500 queries/day (with key)
"""
import math
from datetime import datetime, timezone

import httpx
import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal, CollectorError
from parallax.collectors.registry import register
from parallax.config import settings

log = structlog.get_logger(__name__)

BLS_API_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"

# (series_id, topic_slug, topic_name, category, signal_type)
BLS_SERIES: list[tuple[str, str, str, str, str]] = [
    ("LNS14000000",              "unemployment",         "Unemployment Rate",                    "enterprise",       "bls_unemployment_rate"),
    ("CES0000000001",            "total-nonfarm-jobs",   "Total Nonfarm Payrolls",               "enterprise",       "bls_payroll_count"),
    ("JTS000000000000000JOL",    "job-openings",         "Total Job Openings (JOLTS)",            "enterprise",       "bls_job_openings"),
    ("CES5000000003",            "tech-wages",           "Information Sector Avg Hourly Wages",  "developer_tools",  "bls_hourly_wage"),
    ("CES5500000003",            "finance-wages",        "Finance Sector Avg Hourly Wages",      "fintech",          "bls_hourly_wage"),
    ("CES6000000003",            "professional-wages",   "Professional Services Hourly Wages",   "enterprise",       "bls_hourly_wage"),
]


@register
class BLSCollector(BaseCollector):
    SOURCE_NAME = "bls"
    RATE_LIMIT = 0.5           # conservative; 500/day ≈ 0.006/s, use burst headroom
    DEFAULT_SCHEDULE_MINUTES = 1440  # daily
    REQUIRES_AUTH = False      # key is optional (increases limits)
    TIER = 1

    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        POST all configured series IDs to the BLS API in one request.
        Returns the raw series data list.
        """
        series_ids = [s[0] for s in BLS_SERIES]

        payload: dict = {
            "seriesid": series_ids,
            "latest": True,
        }
        if settings.bls_api_key:
            payload["registrationkey"] = settings.bls_api_key

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    BLS_API_URL,
                    json=payload,
                    headers={"Content-type": "application/json"},
                )
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise CollectorError(f"BLS API request failed: {exc}") from exc

        data = resp.json()
        if data.get("status") != "REQUEST_SUCCEEDED":
            message = " | ".join(data.get("message", ["unknown error"]))
            raise CollectorError(f"BLS API error: {message}")

        return data.get("Results", {}).get("series", [])

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """Emit one signal per BLS series using the latest data point."""
        # Build lookup: series_id → metadata
        meta = {row[0]: row for row in BLS_SERIES}
        signals: list[CollectedSignal] = []

        for series_obj in raw_data:
            series_id = series_obj.get("seriesID", "")
            if series_id not in meta:
                continue

            _, topic_slug, topic_name, category, signal_type = meta[series_id]
            data_points = series_obj.get("data", [])
            if not data_points:
                continue

            # API returns latest first when latest=True
            latest = data_points[0]
            raw_value = latest.get("value", "")

            try:
                value = float(raw_value)
            except (ValueError, TypeError):
                continue

            if not math.isfinite(value):
                continue

            # BLS uses year + period (M01–M12, Q01–Q04, A01)
            year = latest.get("year", "2000")
            period = latest.get("period", "M01")
            month = int(period.lstrip("M").lstrip("Q").lstrip("A") or 1)
            if period.startswith("Q"):
                month = (month - 1) * 3 + 1
            elif period.startswith("A"):
                month = 1
            try:
                ts = datetime(int(year), min(month, 12), 1, tzinfo=timezone.utc)
            except (ValueError, OverflowError):
                ts = datetime.now(timezone.utc)

            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_name,
                    source=self.SOURCE_NAME,
                    signal_type=signal_type,
                    value=value,
                    timestamp=ts,
                    category=category,
                    raw_data={
                        "series_id": series_id,
                        "year": year,
                        "period": period,
                        "period_name": latest.get("periodName", ""),
                    },
                )
            )

        return signals
