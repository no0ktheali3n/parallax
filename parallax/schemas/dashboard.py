from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class SourceStatus(BaseModel):
    status: str
    last_success: Optional[datetime] = None
    last_failure: Optional[datetime] = None
    consecutive_failures: int = 0
    avg_response_ms: Optional[float] = None


class OpportunitySummary(BaseModel):
    topic_slug: str
    topic_name: str
    category: Optional[str] = None
    composite_score: float
    confidence: float
    growth_class: Optional[str] = None
    speed_class: Optional[str] = None
    sparkline_7d: list[float] = []
    component_scores: dict[str, float] = {}
    source_count: int
    scored_at: datetime


class DashboardResponse(BaseModel):
    top_opportunities: list[OpportunitySummary]
    source_health: dict[str, SourceStatus]
    last_scoring_run: Optional[datetime] = None
    total_topics_tracked: int
    data_freshness: dict[str, datetime] = {}
