from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from parallax.db import Base

if TYPE_CHECKING:
    from parallax.models.collection_run import CollectionRun
    from parallax.models.topic import Topic


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), index=True)
    source: Mapped[str] = mapped_column(String(50), index=True)
    signal_type: Mapped[str] = mapped_column(String(50), index=True)

    # Value — normalized to float. Raw value stored in raw_data JSON.
    value: Mapped[float] = mapped_column(Float)
    raw_data: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Temporal
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    collection_run_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("collection_runs.id"), nullable=True
    )

    # Composite index for time-series queries
    __table_args__ = (
        Index("ix_signals_topic_source_ts", "topic_id", "source", "timestamp"),
    )

    # Relationships
    topic: Mapped["Topic"] = relationship(back_populates="signals")
    collection_run: Mapped[Optional["CollectionRun"]] = relationship(
        back_populates="signals"
    )
