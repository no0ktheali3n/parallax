"""Pydantic schemas for all API responses."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel


# ── Topics ────────────────────────────────────────────────────────────────────

class TopicSchema(BaseModel):
    slug: str
    name: str
    category: Optional[str] = None
    growth_class: Optional[str] = None
    speed_class: Optional[str] = None
    seasonality: Optional[str] = None
    first_seen: datetime
    last_updated: datetime
    is_active: bool


class TopicDetail(TopicSchema):
    latest_score: Optional[float] = None
    latest_confidence: Optional[float] = None
    source_count: int = 0
    signal_count: int = 0


# ── Signals ───────────────────────────────────────────────────────────────────

class SignalResponse(BaseModel):
    id: int
    source: str
    signal_type: str
    value: float
    timestamp: datetime
    collected_at: datetime
    raw_data: Optional[dict] = None


# ── Scores ────────────────────────────────────────────────────────────────────

class HeatmapPoint(BaseModel):
    topic_slug: str
    topic_name: str
    composite_score: float
    volume_significance: float
    competition_inverse: float
    confidence: float
    growth_class: Optional[str] = None
    category: Optional[str] = None


# ── Trends ────────────────────────────────────────────────────────────────────

class TrendResponse(BaseModel):
    topic_slug: str
    days: int
    timestamps: list[datetime]
    values: list[float]
    source_breakdown: dict[str, list[float]] = {}


# ── Sources ───────────────────────────────────────────────────────────────────

class CollectionRunResponse(BaseModel):
    id: int
    source: str
    started_at: datetime
    completed_at: Optional[datetime] = None
    status: str
    signals_collected: int
    errors: Optional[dict] = None
