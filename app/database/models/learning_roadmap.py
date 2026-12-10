import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.connection import Base


class LearningRoadmap(Base):
    """SQLAlchemy model representing a personalized learning roadmap."""

    __tablename__ = "learning_roadmaps"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    candidate_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    owner_actor: Mapped[str] = mapped_column(String(120), nullable=False, index=True, default="anonymous")
    skill_gap_analysis_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("skill_gap_analyses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    resume_analysis_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("resume_job_analyses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    session_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("interview_sessions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    job_role: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    overview: Mapped[str] = mapped_column(Text, nullable=False)
    target_skills: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    phases: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    estimated_total_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    overall_progress_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    workflow_session_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    selected_track_name: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    selected_track_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    roadmap_config: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    selection_confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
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

    tasks: Mapped[List["LearningRoadmapTask"]] = relationship(
        "LearningRoadmapTask",
        back_populates="roadmap",
        cascade="all, delete-orphan",
        order_by="LearningRoadmapTask.phase_number, LearningRoadmapTask.week_number",
    )


class LearningRoadmapTask(Base):
    """SQLAlchemy model representing an actionable task in a learning roadmap."""

    __tablename__ = "learning_roadmap_tasks"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    roadmap_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("learning_roadmaps.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    task_key: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    phase_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    week_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    skill_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    skill_category: Mapped[str] = mapped_column(String(80), nullable=False)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False, default="intermediate")
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    learning_objectives: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    practical_exercise: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completion_criteria: Mapped[str] = mapped_column(Text, nullable=False)
    resources: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="not_started", index=True)
    progress_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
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

    roadmap: Mapped["LearningRoadmap"] = relationship("LearningRoadmap", back_populates="tasks")


class RoadmapWorkflowSession(Base):
    """Persisted user-controlled Career Track recommendation, selection, and configuration workflow."""

    __tablename__ = "roadmap_workflow_sessions"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    candidate_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    owner_actor: Mapped[str] = mapped_column(String(120), nullable=False, index=True, default="anonymous")
    input_source: Mapped[str] = mapped_column(String(40), nullable=False, default="job_title")
    original_job_title: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    resume_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("resumes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    resume_analysis_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    skill_gap_analysis_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    extracted_skills: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    missing_skills: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    experience_level: Mapped[str] = mapped_column(String(40), nullable=False, default="mid")
    suggested_tracks: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    selected_track: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    selection_confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    roadmap_config: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    workflow_status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="awaiting_track_selection",
        index=True,
    )
    roadmap_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("learning_roadmaps.id", ondelete="SET NULL"),
        nullable=True,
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
