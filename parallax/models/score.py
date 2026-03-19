from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from parallax.db import Base

if TYPE_CHECKING:
    from parallax.models.topic import Topic


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OpportunityScore(Base):
    __tablename__ = "opportunity_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), index=True)

    # Composite score (0-100)
    composite_score: Mapped[float] = mapped_column(Float, index=True)

    # Component scores (each 0-100)
    trend_velocity: Mapped[float] = mapped_column(Float)
    acceleration: Mapped[float] = mapped_column(Float)
    volume_significance: Mapped[float] = mapped_column(Float)
    anomaly_score: Mapped[float] = mapped_column(Float)
    sentiment_score: Mapped[float] = mapped_column(Float)
    competition_inverse: Mapped[float] = mapped_column(Float)

    # Cross-validation confidence (0-1): proportion of independent sources that agree
    confidence: Mapped[float] = mapped_column(Float)

    # Number of independent sources contributing to this score
    source_count: Mapped[int] = mapped_column(Integer)

    # Weights used for this computation (for reproducibility)
    weights_snapshot: Mapped[dict] = mapped_column(JSON)

    # Temporal
    scored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )

    # Relationships
    topic: Mapped["Topic"] = relationship(back_populates="scores")
