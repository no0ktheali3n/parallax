from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from parallax.db import Base

if TYPE_CHECKING:
    from parallax.models.score import OpportunityScore
    from parallax.models.signal import Signal


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)

    # Classification (updated by classifier)
    growth_class: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )  # "exploding" | "regular" | "peaked" | "declining"
    speed_class: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )  # "exponential" | "linear" | "stationary"
    seasonality: Mapped[Optional[str]] = mapped_column(
        String(10), nullable=True
    )  # "high" | "low" | "none"

    # Metadata
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Relationships
    signals: Mapped[list["Signal"]] = relationship(back_populates="topic")
    scores: Mapped[list["OpportunityScore"]] = relationship(back_populates="topic")
