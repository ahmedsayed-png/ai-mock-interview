import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.connection import Base


class Resume(Base):
    """SQLAlchemy model representing an uploaded candidate resume."""

    __tablename__ = "resumes"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    candidate_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    candidate_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    owner_actor: Mapped[str] = mapped_column(String(120), nullable=False, index=True, default="anonymous")
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_profile: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    extraction_status: Mapped[str] = mapped_column(String(40), nullable=False, default="parsed")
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

    analyses: Mapped[List["ResumeJobAnalysis"]] = relationship(
        "ResumeJobAnalysis",
        back_populates="resume",
        cascade="all, delete-orphan",
    )


class ResumeJobAnalysis(Base):
    """SQLAlchemy model storing Resume vs Job Description analysis results."""

    __tablename__ = "resume_job_analyses"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
    )
    resume_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    owner_actor: Mapped[str] = mapped_column(String(120), nullable=False, index=True, default="anonymous")
    job_source: Mapped[str] = mapped_column(String(40), nullable=False, default="manual")
    erpnext_job_opening: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    job_title: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    job_description_text: Mapped[str] = mapped_column(Text, nullable=False)
    job_description_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    extracted_jd: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    overall_match_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    required_skills_match_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    preferred_skills_match_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    experience_match_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    education_match_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    project_match_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    matching_skills: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    missing_requirements: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    weakly_evidenced_skills: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    experience_comparison: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    education_comparison: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    relevant_projects: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    keywords_found: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    strengths: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    weaknesses: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    resume_suggestions: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    role_prep_recommendations: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    match_summary: Mapped[str] = mapped_column(Text, nullable=False)
    scoring_rubric: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    advisory_notice: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        default="This analysis is advisory only and does not constitute an automated hiring decision.",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    resume: Mapped["Resume"] = relationship("Resume", back_populates="analyses")
