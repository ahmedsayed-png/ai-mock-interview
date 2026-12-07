import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import DateTime, Float, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database.connection import Base


class SkillGapAnalysis(Base):
    """SQLAlchemy model storing post-interview Skill Gap Analysis."""

    __tablename__ = "skill_gap_analyses"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    candidate_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    owner_actor: Mapped[str] = mapped_column(String(120), nullable=False, index=True, default="anonymous")
    job_role: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    erpnext_job_opening: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    resume_analysis_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("resume_job_analyses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    overall_readiness_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    skill_breakdown: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    strongest_skills: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    weakest_skills: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    critical_skill_gaps: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    skills_meeting_expectations: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    skills_requiring_improvement: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
