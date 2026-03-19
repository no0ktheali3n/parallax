from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from parallax.db import Base


class GroundTruth(Base):
    __tablename__ = "ground_truth"

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), index=True)
    outcome: Mapped[str] = mapped_column(
        String(20)
    )  # "success" | "failure" | "moderate"
    outcome_metric: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    outcome_source: Mapped[str] = mapped_column(String(100))
    observation_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    context: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
