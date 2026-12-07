import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, List, Optional
from sqlalchemy import DateTime, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.connection import Base

if TYPE_CHECKING:
    from app.database.models.interview_question import InterviewQuestion
    from app.database.models.interview_answer import InterviewAnswer
    from app.database.models.evaluation_report import EvaluationReport


class InterviewSession(Base):
    """SQLAlchemy model representing an interview session."""

    __tablename__ = "interview_sessions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    candidate_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    candidate_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    chat_session_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    job_role: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    experience_level: Mapped[str] = mapped_column(String(50), nullable=False)
    interview_type: Mapped[str] = mapped_column(String(50), nullable=False)
    language: Mapped[str] = mapped_column(String(50), nullable=False, default="English")
    number_of_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    interview_duration: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # in minutes
    interview_plan: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    current_question_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    interview_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="planned",
        index=True,
    )
    # ERPNext Recruitment references (nullable for standalone mock interviews)
    erpnext_job_opening: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    erpnext_job_applicant: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    erpnext_assessment_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    erpnext_interview_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    erpnext_interview_round: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    erpnext_sync_status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="not_applicable",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Relationships
    questions: Mapped[List["InterviewQuestion"]] = relationship(
        "InterviewQuestion",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="InterviewQuestion.question_index",
    )
    answers: Mapped[List["InterviewAnswer"]] = relationship(
        "InterviewAnswer",
        back_populates="session",
        cascade="all, delete-orphan",
    )
    report: Mapped[Optional["EvaluationReport"]] = relationship(
        "EvaluationReport",
        back_populates="session",
        uselist=False,
        cascade="all, delete-orphan",
    )
