"""Database model for persistent Agent Activity & LangGraph Execution Trace events."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, ForeignKey, Index, String, Text

from app.database.connection import Base


class AgentActivityEvent(Base):
    """Persisted structured execution event emitted by LangGraph nodes, routers, and tools."""

    __tablename__ = "agent_activity_events"

    event_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(
        String(36),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    trace_id = Column(String(36), nullable=False, index=True)
    parent_event_id = Column(String(36), nullable=True, index=True)

    agent_name = Column(String(100), nullable=False, index=True)
    node_name = Column(String(100), nullable=False, index=True)
    event_type = Column(String(50), nullable=False, index=True)
    action_name = Column(String(120), nullable=False)
    status = Column(String(30), nullable=False, index=True)

    safe_input_summary = Column(Text, nullable=True)
    safe_output_summary = Column(Text, nullable=True)
    decision_summary = Column(Text, nullable=True)
    selected_route = Column(String(100), nullable=True)
    tool_name = Column(String(100), nullable=True, index=True)

    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    duration_ms = Column(Float, nullable=True)
    error_code = Column(String(80), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        Index("ix_aae_session_created", "session_id", "created_at"),
        Index("ix_aae_session_trace", "session_id", "trace_id"),
    )
