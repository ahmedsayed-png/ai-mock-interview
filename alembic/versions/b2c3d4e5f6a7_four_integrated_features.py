"""Add tables for Resume Analysis, Skill Gap Analysis, and Personalized Learning Roadmap

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-07 01:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create tables for resumes, resume_job_analyses, skill_gap_analyses, learning_roadmaps, learning_roadmap_tasks."""
    op.create_table(
        "resumes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=255), nullable=False),
        sa.Column("candidate_name", sa.String(length=120), nullable=True),
        sa.Column("owner_actor", sa.String(length=120), nullable=False, server_default="anonymous"),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=False),
        sa.Column("parsed_profile", sa.JSON(), nullable=True),
        sa.Column("extraction_status", sa.String(length=40), nullable=False, server_default="parsed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stored_filename"),
    )
    op.create_index(op.f("ix_resumes_id"), "resumes", ["id"], unique=False)
    op.create_index(op.f("ix_resumes_candidate_id"), "resumes", ["candidate_id"], unique=False)
    op.create_index(op.f("ix_resumes_owner_actor"), "resumes", ["owner_actor"], unique=False)
    op.create_index(op.f("ix_resumes_sha256_hash"), "resumes", ["sha256_hash"], unique=False)

    op.create_table(
        "resume_job_analyses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("resume_id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=255), nullable=False),
        sa.Column("owner_actor", sa.String(length=120), nullable=False, server_default="anonymous"),
        sa.Column("job_source", sa.String(length=40), nullable=False, server_default="manual"),
        sa.Column("erpnext_job_opening", sa.String(length=120), nullable=True),
        sa.Column("job_title", sa.String(length=200), nullable=False),
        sa.Column("job_description_text", sa.Text(), nullable=False),
        sa.Column("job_description_hash", sa.String(length=64), nullable=False),
        sa.Column("extracted_jd", sa.JSON(), nullable=True),
        sa.Column("overall_match_score", sa.Float(), nullable=False),
        sa.Column("required_skills_match_score", sa.Float(), nullable=False),
        sa.Column("preferred_skills_match_score", sa.Float(), nullable=False),
        sa.Column("experience_match_score", sa.Float(), nullable=False),
        sa.Column("education_match_score", sa.Float(), nullable=True),
        sa.Column("project_match_score", sa.Float(), nullable=True),
        sa.Column("matching_skills", sa.JSON(), nullable=True),
        sa.Column("missing_requirements", sa.JSON(), nullable=True),
        sa.Column("weakly_evidenced_skills", sa.JSON(), nullable=True),
        sa.Column("experience_comparison", sa.JSON(), nullable=True),
        sa.Column("education_comparison", sa.JSON(), nullable=True),
        sa.Column("relevant_projects", sa.JSON(), nullable=True),
        sa.Column("keywords_found", sa.JSON(), nullable=True),
        sa.Column("strengths", sa.JSON(), nullable=True),
        sa.Column("weaknesses", sa.JSON(), nullable=True),
        sa.Column("resume_suggestions", sa.JSON(), nullable=True),
        sa.Column("role_prep_recommendations", sa.JSON(), nullable=True),
        sa.Column("match_summary", sa.Text(), nullable=False),
        sa.Column("scoring_rubric", sa.JSON(), nullable=True),
        sa.Column("advisory_notice", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["resume_id"], ["resumes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_resume_job_analyses_id"), "resume_job_analyses", ["id"], unique=False)
    op.create_index(op.f("ix_resume_job_analyses_resume_id"), "resume_job_analyses", ["resume_id"], unique=False)
    op.create_index(op.f("ix_resume_job_analyses_candidate_id"), "resume_job_analyses", ["candidate_id"], unique=False)
    op.create_index(op.f("ix_resume_job_analyses_owner_actor"), "resume_job_analyses", ["owner_actor"], unique=False)
    op.create_index(op.f("ix_resume_job_analyses_erpnext_job_opening"), "resume_job_analyses", ["erpnext_job_opening"], unique=False)
    op.create_index(op.f("ix_resume_job_analyses_job_title"), "resume_job_analyses", ["job_title"], unique=False)
    op.create_index(op.f("ix_resume_job_analyses_job_description_hash"), "resume_job_analyses", ["job_description_hash"], unique=False)
    op.create_index(op.f("ix_resume_job_analyses_created_at"), "resume_job_analyses", ["created_at"], unique=False)

    op.create_table(
        "skill_gap_analyses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=255), nullable=False),
        sa.Column("owner_actor", sa.String(length=120), nullable=False, server_default="anonymous"),
        sa.Column("job_role", sa.String(length=120), nullable=False),
        sa.Column("erpnext_job_opening", sa.String(length=120), nullable=True),
        sa.Column("resume_analysis_id", sa.String(length=36), nullable=True),
        sa.Column("overall_readiness_score", sa.Float(), nullable=False),
        sa.Column("skill_breakdown", sa.JSON(), nullable=True),
        sa.Column("strongest_skills", sa.JSON(), nullable=True),
        sa.Column("weakest_skills", sa.JSON(), nullable=True),
        sa.Column("critical_skill_gaps", sa.JSON(), nullable=True),
        sa.Column("skills_meeting_expectations", sa.JSON(), nullable=True),
        sa.Column("skills_requiring_improvement", sa.JSON(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resume_analysis_id"], ["resume_job_analyses.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id"),
    )
    op.create_index(op.f("ix_skill_gap_analyses_id"), "skill_gap_analyses", ["id"], unique=False)
    op.create_index(op.f("ix_skill_gap_analyses_session_id"), "skill_gap_analyses", ["session_id"], unique=True)
    op.create_index(op.f("ix_skill_gap_analyses_candidate_id"), "skill_gap_analyses", ["candidate_id"], unique=False)
    op.create_index(op.f("ix_skill_gap_analyses_owner_actor"), "skill_gap_analyses", ["owner_actor"], unique=False)
    op.create_index(op.f("ix_skill_gap_analyses_job_role"), "skill_gap_analyses", ["job_role"], unique=False)
    op.create_index(op.f("ix_skill_gap_analyses_erpnext_job_opening"), "skill_gap_analyses", ["erpnext_job_opening"], unique=False)
    op.create_index(op.f("ix_skill_gap_analyses_resume_analysis_id"), "skill_gap_analyses", ["resume_analysis_id"], unique=False)
    op.create_index(op.f("ix_skill_gap_analyses_created_at"), "skill_gap_analyses", ["created_at"], unique=False)

    op.create_table(
        "learning_roadmaps",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=255), nullable=False),
        sa.Column("owner_actor", sa.String(length=120), nullable=False, server_default="anonymous"),
        sa.Column("skill_gap_analysis_id", sa.String(length=36), nullable=True),
        sa.Column("resume_analysis_id", sa.String(length=36), nullable=True),
        sa.Column("session_id", sa.String(length=36), nullable=True),
        sa.Column("job_role", sa.String(length=120), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("overview", sa.Text(), nullable=False),
        sa.Column("target_skills", sa.JSON(), nullable=True),
        sa.Column("phases", sa.JSON(), nullable=True),
        sa.Column("estimated_total_hours", sa.Float(), nullable=False, server_default="0"),
        sa.Column("overall_progress_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["skill_gap_analysis_id"], ["skill_gap_analyses.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["resume_analysis_id"], ["resume_job_analyses.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_learning_roadmaps_id"), "learning_roadmaps", ["id"], unique=False)
    op.create_index(op.f("ix_learning_roadmaps_candidate_id"), "learning_roadmaps", ["candidate_id"], unique=False)
    op.create_index(op.f("ix_learning_roadmaps_owner_actor"), "learning_roadmaps", ["owner_actor"], unique=False)
    op.create_index(op.f("ix_learning_roadmaps_skill_gap_analysis_id"), "learning_roadmaps", ["skill_gap_analysis_id"], unique=False)
    op.create_index(op.f("ix_learning_roadmaps_resume_analysis_id"), "learning_roadmaps", ["resume_analysis_id"], unique=False)
    op.create_index(op.f("ix_learning_roadmaps_session_id"), "learning_roadmaps", ["session_id"], unique=False)
    op.create_index(op.f("ix_learning_roadmaps_job_role"), "learning_roadmaps", ["job_role"], unique=False)
    op.create_index(op.f("ix_learning_roadmaps_is_active"), "learning_roadmaps", ["is_active"], unique=False)
    op.create_index(op.f("ix_learning_roadmaps_created_at"), "learning_roadmaps", ["created_at"], unique=False)

    op.create_table(
        "learning_roadmap_tasks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("roadmap_id", sa.String(length=36), nullable=False),
        sa.Column("candidate_id", sa.String(length=255), nullable=False),
        sa.Column("task_key", sa.String(length=160), nullable=False),
        sa.Column("phase_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("week_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("skill_name", sa.String(length=120), nullable=False),
        sa.Column("skill_category", sa.String(length=80), nullable=False),
        sa.Column("priority", sa.String(length=20), nullable=False, server_default="medium"),
        sa.Column("difficulty", sa.String(length=20), nullable=False, server_default="intermediate"),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("learning_objectives", sa.JSON(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("practical_exercise", sa.Text(), nullable=True),
        sa.Column("completion_criteria", sa.Text(), nullable=False),
        sa.Column("resources", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="not_started"),
        sa.Column("progress_notes", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["roadmap_id"], ["learning_roadmaps.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_learning_roadmap_tasks_id"), "learning_roadmap_tasks", ["id"], unique=False)
    op.create_index(op.f("ix_learning_roadmap_tasks_roadmap_id"), "learning_roadmap_tasks", ["roadmap_id"], unique=False)
    op.create_index(op.f("ix_learning_roadmap_tasks_candidate_id"), "learning_roadmap_tasks", ["candidate_id"], unique=False)
    op.create_index(op.f("ix_learning_roadmap_tasks_task_key"), "learning_roadmap_tasks", ["task_key"], unique=False)
    op.create_index(op.f("ix_learning_roadmap_tasks_skill_name"), "learning_roadmap_tasks", ["skill_name"], unique=False)
    op.create_index(op.f("ix_learning_roadmap_tasks_status"), "learning_roadmap_tasks", ["status"], unique=False)


def downgrade() -> None:
    """Drop tables for learning_roadmap_tasks, learning_roadmaps, skill_gap_analyses, resume_job_analyses, resumes."""
    op.drop_table("learning_roadmap_tasks")
    op.drop_table("learning_roadmaps")
    op.drop_table("skill_gap_analyses")
    op.drop_table("resume_job_analyses")
    op.drop_table("resumes")
