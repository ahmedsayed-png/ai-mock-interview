"""add interview_question_history table

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-10 02:07:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if "interview_question_history" not in existing_tables:
        op.create_table(
            "interview_question_history",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("candidate_id", sa.String(length=255), nullable=False),
            sa.Column("job_opening_id", sa.String(length=120), nullable=False),
            sa.Column("interview_session_id", sa.String(length=36), nullable=False),
            sa.Column("question_id", sa.String(length=64), nullable=True),
            sa.Column("question_text", sa.Text(), nullable=False),
            sa.Column("normalized_question", sa.Text(), nullable=False),
            sa.Column("question_fingerprint", sa.String(length=64), nullable=False),
            sa.Column("competency", sa.String(length=120), nullable=True),
            sa.Column("skill", sa.String(length=120), nullable=True),
            sa.Column("difficulty", sa.String(length=40), nullable=True),
            sa.Column("question_type", sa.String(length=40), nullable=True),
            sa.Column("is_follow_up", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["interview_session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "candidate_id",
                "job_opening_id",
                "question_fingerprint",
                name="uq_candidate_opening_question_fp",
            ),
        )
    existing_indexes = {
        idx["name"] for idx in inspector.get_indexes("interview_question_history")
    }
    for idx_name, cols in [
        ("ix_iqh_candidate_opening", ["candidate_id", "job_opening_id"]),
        ("ix_interview_question_history_candidate_id", ["candidate_id"]),
        ("ix_interview_question_history_job_opening_id", ["job_opening_id"]),
        ("ix_interview_question_history_interview_session_id", ["interview_session_id"]),
        ("ix_interview_question_history_question_fingerprint", ["question_fingerprint"]),
    ]:
        if idx_name not in existing_indexes:
            op.create_index(idx_name, "interview_question_history", cols)


def downgrade() -> None:
    op.drop_index("ix_interview_question_history_question_fingerprint", table_name="interview_question_history")
    op.drop_index("ix_interview_question_history_interview_session_id", table_name="interview_question_history")
    op.drop_index("ix_interview_question_history_job_opening_id", table_name="interview_question_history")
    op.drop_index("ix_interview_question_history_candidate_id", table_name="interview_question_history")
    op.drop_index("ix_iqh_candidate_opening", table_name="interview_question_history")
    op.drop_table("interview_question_history")
