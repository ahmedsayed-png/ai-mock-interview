"""add roadmap_workflow_sessions and selection fields

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-10 04:08:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "roadmap_workflow_sessions" not in existing_tables:
        op.create_table(
            "roadmap_workflow_sessions",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("candidate_id", sa.String(length=255), nullable=False),
            sa.Column("owner_actor", sa.String(length=120), nullable=False),
            sa.Column("input_source", sa.String(length=40), nullable=False),
            sa.Column("original_job_title", sa.String(length=160), nullable=True),
            sa.Column("resume_id", sa.String(length=36), nullable=True),
            sa.Column("resume_analysis_id", sa.String(length=36), nullable=True),
            sa.Column("skill_gap_analysis_id", sa.String(length=36), nullable=True),
            sa.Column("extracted_skills", sa.JSON(), nullable=True),
            sa.Column("missing_skills", sa.JSON(), nullable=True),
            sa.Column("experience_level", sa.String(length=40), nullable=False, server_default="mid"),
            sa.Column("suggested_tracks", sa.JSON(), nullable=True),
            sa.Column("selected_track", sa.JSON(), nullable=True),
            sa.Column("selection_confirmed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("roadmap_config", sa.JSON(), nullable=True),
            sa.Column("workflow_status", sa.String(length=40), nullable=False),
            sa.Column("roadmap_id", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["resume_id"], ["resumes.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["roadmap_id"], ["learning_roadmaps.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_rws_candidate_id", "roadmap_workflow_sessions", ["candidate_id"])
        op.create_index("ix_rws_workflow_status", "roadmap_workflow_sessions", ["workflow_status"])

    lr_cols = {c["name"] for c in inspector.get_columns("learning_roadmaps")}
    for col_name, col_obj in [
        ("workflow_session_id", sa.Column("workflow_session_id", sa.String(length=36), nullable=True)),
        ("selected_track_name", sa.Column("selected_track_name", sa.String(length=160), nullable=True)),
        ("selected_track_description", sa.Column("selected_track_description", sa.Text(), nullable=True)),
        ("roadmap_config", sa.Column("roadmap_config", sa.JSON(), nullable=True)),
        ("selection_confirmed_at", sa.Column("selection_confirmed_at", sa.DateTime(timezone=True), nullable=True)),
    ]:
        if col_name not in lr_cols:
            op.add_column("learning_roadmaps", col_obj)


def downgrade() -> None:
    for col_name in [
        "selection_confirmed_at",
        "roadmap_config",
        "selected_track_description",
        "selected_track_name",
        "workflow_session_id",
    ]:
        op.drop_column("learning_roadmaps", col_name)
    op.drop_index("ix_rws_workflow_status", table_name="roadmap_workflow_sessions")
    op.drop_index("ix_rws_candidate_id", table_name="roadmap_workflow_sessions")
    op.drop_table("roadmap_workflow_sessions")
