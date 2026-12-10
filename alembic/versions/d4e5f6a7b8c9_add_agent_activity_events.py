"""add agent_activity_events table

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-10 03:18:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if "agent_activity_events" not in existing_tables:
        op.create_table(
            "agent_activity_events",
            sa.Column("event_id", sa.String(length=36), nullable=False),
            sa.Column("session_id", sa.String(length=36), nullable=False),
            sa.Column("trace_id", sa.String(length=36), nullable=False),
            sa.Column("parent_event_id", sa.String(length=36), nullable=True),
            sa.Column("agent_name", sa.String(length=100), nullable=False),
            sa.Column("node_name", sa.String(length=100), nullable=False),
            sa.Column("event_type", sa.String(length=50), nullable=False),
            sa.Column("action_name", sa.String(length=120), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("safe_input_summary", sa.Text(), nullable=True),
            sa.Column("safe_output_summary", sa.Text(), nullable=True),
            sa.Column("decision_summary", sa.Text(), nullable=True),
            sa.Column("selected_route", sa.String(length=100), nullable=True),
            sa.Column("tool_name", sa.String(length=100), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("duration_ms", sa.Float(), nullable=True),
            sa.Column("error_code", sa.String(length=80), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("event_id"),
        )

    existing_indexes = {
        idx["name"] for idx in inspector.get_indexes("agent_activity_events")
    }
    for idx_name, cols in [
        ("ix_aae_session_created", ["session_id", "created_at"]),
        ("ix_aae_session_trace", ["session_id", "trace_id"]),
        ("ix_agent_activity_events_session_id", ["session_id"]),
        ("ix_agent_activity_events_trace_id", ["trace_id"]),
        ("ix_agent_activity_events_parent_event_id", ["parent_event_id"]),
        ("ix_agent_activity_events_agent_name", ["agent_name"]),
        ("ix_agent_activity_events_node_name", ["node_name"]),
        ("ix_agent_activity_events_event_type", ["event_type"]),
        ("ix_agent_activity_events_status", ["status"]),
        ("ix_agent_activity_events_tool_name", ["tool_name"]),
        ("ix_agent_activity_events_created_at", ["created_at"]),
    ]:
        if idx_name not in existing_indexes:
            op.create_index(idx_name, "agent_activity_events", cols)


def downgrade() -> None:
    for idx_name in [
        "ix_agent_activity_events_created_at",
        "ix_agent_activity_events_tool_name",
        "ix_agent_activity_events_status",
        "ix_agent_activity_events_event_type",
        "ix_agent_activity_events_node_name",
        "ix_agent_activity_events_agent_name",
        "ix_agent_activity_events_parent_event_id",
        "ix_agent_activity_events_trace_id",
        "ix_agent_activity_events_session_id",
        "ix_aae_session_trace",
        "ix_aae_session_created",
    ]:
        op.drop_index(idx_name, table_name="agent_activity_events")
    op.drop_table("agent_activity_events")
