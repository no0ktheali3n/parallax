from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


class CollectorError(Exception):
    """Raised when a collector fails to fetch or normalize data."""


@dataclass
class CollectedSignal:
    """Standard output format from any collector."""

    topic_slug: str
    topic_name: str
    source: str
    signal_type: str
    value: float
    timestamp: datetime
    raw_data: Optional[dict] = None
    category: Optional[str] = None


class BaseCollector(ABC):
    """Abstract base for all API source collectors."""

    SOURCE_NAME: str
    RATE_LIMIT: float = 1.0
    CIRCUIT_BREAKER_FAIL_MAX: int = 5
    CIRCUIT_BREAKER_RESET_SEC: int = 60
    DEFAULT_SCHEDULE_MINUTES: int = 120
    REQUIRES_AUTH: bool = False
    TIER: int = 1

    @abstractmethod
    async def fetch(self, topics: list[str]) -> list[dict]:
        """
        Fetch raw data from the API.
        May raise CollectorError on failure.
        Returns raw API response data.
        """
        ...

    @abstractmethod
    def normalize(self, raw_data: list[dict]) -> list[CollectedSignal]:
        """
        Transform raw API data into standardized CollectedSignal objects.
        Must be deterministic and idempotent.
        Must never crash on empty input.
        """
        ...

    async def collect(self, topics: list[str]) -> list[CollectedSignal]:
        """Full collection pipeline: fetch + normalize."""
        raw = await self.fetch(topics)
        return self.normalize(raw)

    def health_check(self) -> bool:
        """Optional: lightweight check that the API is reachable."""
        return True
