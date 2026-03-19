import asyncio
import math
from datetime import datetime, timezone
from typing import Any

import structlog

from parallax.collectors.base import BaseCollector, CollectedSignal, CollectorError
from parallax.collectors.registry import register

log = structlog.get_logger(__name__)

_BATCH_SIZE = 5  # pytrends max keywords per request


@register
class PyTrendsCollector(BaseCollector):
    SOURCE_NAME = "google_trends"
    RATE_LIMIT = 0.5  # ~30/min max; use 0.5/s to stay safe
    DEFAULT_SCHEDULE_MINUTES = 360
    REQUIRES_AUTH = False
    TIER = 1

    def _fetch_sync(self, topics: list[str]) -> list[dict]:
        """Synchronous pytrends fetch. Always run via asyncio.to_thread."""
        from pytrends.request import TrendReq  # lazy import to avoid import-time side effects

        results: list[dict] = []

        for i in range(0, len(topics), _BATCH_SIZE):
            batch = topics[i : i + _BATCH_SIZE]
            try:
                pt = TrendReq(hl="en-US", tz=0)
                pt.build_payload(
                    kw_list=batch,
                    cat=0,
                    timeframe="today 3-m",
                    geo="",
                    gprop="",
                )
                df = pt.interest_over_time()

                if df is None or df.empty:
                    continue

                if "isPartial" in df.columns:
                    df = df.drop(columns=["isPartial"])

                for keyword in batch:
                    if keyword not in df.columns:
                        continue
                    series = df[keyword]
                    if series.empty:
                        continue
                    results.append(
                        {
                            "topic_slug": keyword,
                            "values": [float(v) for v in series.tolist()],
                            "dates": [str(d) for d in series.index.tolist()],
                        }
                    )
            except Exception as exc:
                log.warning("pytrends_batch_error", batch=batch, error=str(exc))
                continue

        return results

    async def fetch(self, topics: list[str]) -> list[dict]:
        """Run synchronous pytrends fetch in a thread executor."""
        return await asyncio.to_thread(self._fetch_sync, topics)

    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """Emit the latest search-volume index for each topic."""
        signals: list[CollectedSignal] = []
        now = datetime.now(timezone.utc)

        for entry in raw_data:
            topic_slug = entry.get("topic_slug", "")
            values: list[float] = entry.get("values", [])
            dates: list[str] = entry.get("dates", [])

            if not topic_slug or not values:
                continue

            latest_value = values[-1] if values else 0.0
            if not math.isfinite(latest_value):
                latest_value = 0.0

            try:
                ts = (
                    datetime.fromisoformat(dates[-1]).replace(tzinfo=timezone.utc)
                    if dates
                    else now
                )
            except (ValueError, IndexError):
                ts = now

            signals.append(
                CollectedSignal(
                    topic_slug=topic_slug,
                    topic_name=topic_slug.replace("-", " ").title(),
                    source=self.SOURCE_NAME,
                    signal_type="search_volume_index",
                    value=latest_value,
                    timestamp=ts,
                    raw_data={"values": values[-10:], "dates": dates[-10:]},
                )
            )

        return signals
