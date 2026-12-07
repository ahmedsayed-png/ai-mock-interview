"""Add ERPNext recruitment, governance, observability, and Supabase RLS support

Revision ID: a1b2c3d4e5f6
Revises: 4244f8376bbd
Create Date: 2026-12-06 23:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "4244f8376bbd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Non-destructive upgrade extending interview_sessions and adding governance/ERPNext tables."""
    op.add_column("interview_sessions", sa.Column("candidate_email", sa.String(length=255), nullable=True))
    op.add_column("interview_sessions", sa.Column("chat_session_id", sa.String(length=120), nullable=True))
    op.add_column("interview_sessions", sa.Column("erpnext_job_opening", sa.String(length=120), nullable=True))
    op.add_column("interview_sessions", sa.Column("erpnext_job_applicant", sa.String(length=120), nullable=True))
    op.add_column("interview_sessions", sa.Column("erpnext_assessment_id", sa.String(length=120), nullable=True))
    op.add_column("interview_sessions", sa.Column("erpnext_interview_id", sa.String(length=120), nullable=True))
    op.add_column("interview_sessions", sa.Column("erpnext_interview_round", sa.String(length=120), nullable=True))
    op.add_column(
        "interview_sessions",
        sa.Column("erpnext_sync_status", sa.String(length=50), nullable=False, server_default="not_applicable"),
    )

    op.create_index(op.f("ix_interview_sessions_candidate_email"), "interview_sessions", ["candidate_email"], unique=False)
    op.create_index(op.f("ix_interview_sessions_chat_session_id"), "interview_sessions", ["chat_session_id"], unique=False)
    op.create_index(op.f("ix_interview_sessions_erpnext_job_opening"), "interview_sessions", ["erpnext_job_opening"], unique=False)
    op.create_index(op.f("ix_interview_sessions_erpnext_job_applicant"), "interview_sessions", ["erpnext_job_applicant"], unique=False)

    op.create_table(
        "erpnext_sync_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("job_opening_id", sa.String(length=120), nullable=True),
        sa.Column("job_applicant_id", sa.String(length=120), nullable=True),
        sa.Column("assessment_docname", sa.String(length=120), nullable=True),
        sa.Column("interview_round", sa.String(length=120), nullable=True),
        sa.Column("interview_docname", sa.String(length=120), nullable=True),
        sa.Column("sync_status", sa.String(length=50), nullable=False),
        sa.Column("approval_status", sa.String(length=50), nullable=False),
        sa.Column("approved_by", sa.String(length=120), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
        sa.UniqueConstraint("session_id"),
    )
    op.create_index(op.f("ix_erpnext_sync_records_id"), "erpnext_sync_records", ["id"], unique=False)
    op.create_index(op.f("ix_erpnext_sync_records_sync_status"), "erpnext_sync_records", ["sync_status"], unique=False)

    op.create_table(
        "human_approval_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("action_type", sa.String(length=80), nullable=False),
        sa.Column("target_doctype", sa.String(length=80), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("requested_by", sa.String(length=120), nullable=False),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_human_approval_requests_id"), "human_approval_requests", ["id"], unique=False)
    op.create_index(op.f("ix_human_approval_requests_session_id"), "human_approval_requests", ["session_id"], unique=False)
    op.create_index(op.f("ix_human_approval_requests_status"), "human_approval_requests", ["status"], unique=False)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=True),
        sa.Column("resource_type", sa.String(length=80), nullable=True),
        sa.Column("resource_id", sa.String(length=120), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_logs_event_type"), "audit_logs", ["event_type"], unique=False)
    op.create_index(op.f("ix_audit_logs_session_id"), "audit_logs", ["session_id"], unique=False)
    op.create_index(op.f("ix_audit_logs_created_at"), "audit_logs", ["created_at"], unique=False)

    op.create_table(
        "llm_usage_metrics",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=True),
        sa.Column("agent_name", sa.String(length=80), nullable=False),
        sa.Column("model_name", sa.String(length=80), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("iterations", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_llm_usage_metrics_session_id"), "llm_usage_metrics", ["session_id"], unique=False)
    op.create_index(op.f("ix_llm_usage_metrics_agent_name"), "llm_usage_metrics", ["agent_name"], unique=False)

    # Apply Supabase RLS policies safely if running on Supabase PostgreSQL
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                    ALTER TABLE interview_sessions ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE interview_questions ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE interview_answers ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE evaluation_reports ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE erpnext_sync_records ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE human_approval_requests ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
                    ALTER TABLE llm_usage_metrics ENABLE ROW LEVEL SECURITY;

                    IF NOT EXISTS (
                        SELECT 1 FROM pg_policies WHERE tablename = 'interview_sessions' AND policyname = 'service_role_all_sessions'
                    ) THEN
                        CREATE POLICY service_role_all_sessions ON interview_sessions FOR ALL TO service_role USING (true) WITH CHECK (true);
                    END IF;
                END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    """Revert governance, ERPNext, and session extension changes."""
    op.drop_index(op.f("ix_llm_usage_metrics_agent_name"), table_name="llm_usage_metrics")
    op.drop_index(op.f("ix_llm_usage_metrics_session_id"), table_name="llm_usage_metrics")
    op.drop_table("llm_usage_metrics")

    op.drop_index(op.f("ix_audit_logs_created_at"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_session_id"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_event_type"), table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index(op.f("ix_human_approval_requests_status"), table_name="human_approval_requests")
    op.drop_index(op.f("ix_human_approval_requests_session_id"), table_name="human_approval_requests")
    op.drop_index(op.f("ix_human_approval_requests_id"), table_name="human_approval_requests")
    op.drop_table("human_approval_requests")

    op.drop_index(op.f("ix_erpnext_sync_records_sync_status"), table_name="erpnext_sync_records")
    op.drop_index(op.f("ix_erpnext_sync_records_id"), table_name="erpnext_sync_records")
    op.drop_table("erpnext_sync_records")

    op.drop_index(op.f("ix_interview_sessions_erpnext_job_applicant"), table_name="interview_sessions")
    op.drop_index(op.f("ix_interview_sessions_erpnext_job_opening"), table_name="interview_sessions")
    op.drop_index(op.f("ix_interview_sessions_chat_session_id"), table_name="interview_sessions")
    op.drop_index(op.f("ix_interview_sessions_candidate_email"), table_name="interview_sessions")

    op.drop_column("interview_sessions", "erpnext_sync_status")
    op.drop_column("interview_sessions", "erpnext_interview_round")
    op.drop_column("interview_sessions", "erpnext_interview_id")
    op.drop_column("interview_sessions", "erpnext_assessment_id")
    op.drop_column("interview_sessions", "erpnext_job_applicant")
    op.drop_column("interview_sessions", "erpnext_job_opening")
    op.drop_column("interview_sessions", "chat_session_id")
    op.drop_column("interview_sessions", "candidate_email")
