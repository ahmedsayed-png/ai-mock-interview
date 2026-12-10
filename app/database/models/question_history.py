import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


class InterviewQuestionHistory(Base):
    """Persistent question memory scoped to (candidate_id, job_opening_id) to prevent repeats."""

    __tablename__ = "interview_question_history"
    __table_args__ = (
        UniqueConstraint(
            "candidate_id",
            "job_opening_id",
            "question_fingerprint",
            name="uq_candidate_opening_question_fp",
        ),
        Index("ix_iqh_candidate_opening", "candidate_id", "job_opening_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    candidate_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    job_opening_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    interview_session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_question: Mapped[str] = mapped_column(Text, nullable=False)
    question_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    competency: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    skill: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    difficulty: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    question_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    is_follow_up: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    asked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
