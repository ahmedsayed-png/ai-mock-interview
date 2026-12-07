import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database.connection import Base


class ErpNextSyncRecord(Base):
    """Tracks idempotent synchronization between an InterviewSession and ERPNext doctypes."""

    __tablename__ = "erpnext_sync_records"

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
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    job_opening_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    job_applicant_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    assessment_docname: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    interview_round: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    interview_docname: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    sync_status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending", index=True)
    approval_status: Mapped[str] = mapped_column(String(50), nullable=False, default="not_required")
    approved_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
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
