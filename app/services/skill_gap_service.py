import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.agents.skill_gap_analyzer import SkillGapAnalyzer
from app.core.logging import get_logger
from app.core.security import ActorContext, enforce_candidate_ownership, record_audit_event, resolve_candidate_id
from app.database.models.resume import ResumeJobAnalysis
from app.database.models.skill_gap import SkillGapAnalysis
from app.database.repositories.interview_repository import InterviewRepository
from app.integrations.erpnext.client import ERPNextClient

logger = get_logger(__name__)


class SkillGapService:
    """Service managing Skill Gap Analysis generation, retrieval, and persistence."""

    def __init__(
        self,
        db: Session,
        analyzer: Optional[SkillGapAnalyzer] = None,
        erpnext_client: Optional[ERPNextClient] = None,
    ):
        self.db = db
        self.repo = InterviewRepository(db)
        self.analyzer = analyzer or SkillGapAnalyzer()
        self.erpnext_client = erpnext_client

    def generate_for_session(
        self,
        session_id: str,
        actor: ActorContext,
        resume_analysis_id: Optional[str] = None,
        candidate_id: Optional[str] = None,
        force_regenerate: bool = False,
    ) -> SkillGapAnalysis:
        session = self.repo.get_session_by_id(session_id)
        if not session:
            raise ValueError(f"Interview session '{session_id}' not found.")
        if session.interview_status != "completed":
            raise ValueError(
                f"Skill Gap Analysis requires a completed interview session (current status: '{session.interview_status}')."
            )

        resolved_cand = resolve_candidate_id(
            actor,
            candidate_id or session.candidate_email or session.candidate_name,
        )

        existing = (
            self.db.query(SkillGapAnalysis)
            .filter(SkillGapAnalysis.session_id == session_id)
            .first()
        )
        if existing and not force_regenerate:
            enforce_candidate_ownership(
                actor=actor,
                owner_actor=existing.owner_actor,
                record_candidate_id=existing.candidate_id,
                requested_candidate_id=candidate_id,
            )
            return existing

        resume_analysis: Optional[ResumeJobAnalysis] = None
        if resume_analysis_id:
            resume_analysis = (
                self.db.query(ResumeJobAnalysis)
                .filter(ResumeJobAnalysis.id == resume_analysis_id)
                .first()
            )
            if not resume_analysis:
                raise ValueError(f"Resume analysis '{resume_analysis_id}' not found.")
            enforce_candidate_ownership(
                actor=actor,
                owner_actor=resume_analysis.owner_actor,
                record_candidate_id=resume_analysis.candidate_id,
                requested_candidate_id=candidate_id,
            )

        erpnext_skills: List[str] = []
        if session.erpnext_job_opening:
            client = self.erpnext_client or ERPNextClient()
            if client.is_configured:
                try:
                    opening = client.get_job_opening(session.erpnext_job_opening)
                    if opening.get("designation"):
                        erpnext_skills = client.get_designation_skills(opening["designation"])
                except Exception as exc:
                    logger.warning(f"Could not fetch ERPNext designation skills: {exc}")

        questions = self.repo.get_questions_by_session_id(session_id)
        answers = self.repo.get_answers_by_session_id(session_id)
        report = self.repo.get_report_by_session_id(session_id)

        result = self.analyzer.analyze(
            session=session,
            questions=questions,
            answers=answers,
            report=report,
            erpnext_skills=erpnext_skills,
            resume_analysis=resume_analysis,
            db=self.db,
        )

        now = datetime.now(timezone.utc)
        if existing:
            existing.resume_analysis_id = resume_analysis_id
            existing.overall_readiness_score = result["overall_readiness_score"]
            existing.skill_breakdown = result["skill_breakdown"]
            existing.strongest_skills = result["strongest_skills"]
            existing.weakest_skills = result["weakest_skills"]
            existing.critical_skill_gaps = result["critical_skill_gaps"]
            existing.skills_meeting_expectations = result["skills_meeting_expectations"]
            existing.skills_requiring_improvement = result["skills_requiring_improvement"]
            existing.summary = result["summary"]
            existing.updated_at = now
            self.db.add(existing)
            self.db.commit()
            self.db.refresh(existing)
            record = existing
        else:
            record = SkillGapAnalysis(
                id=str(uuid.uuid4()),
                session_id=session.id,
                candidate_id=resolved_cand,
                owner_actor=actor.actor,
                job_role=session.job_role,
                erpnext_job_opening=session.erpnext_job_opening,
                resume_analysis_id=resume_analysis_id,
                overall_readiness_score=result["overall_readiness_score"],
                skill_breakdown=result["skill_breakdown"],
                strongest_skills=result["strongest_skills"],
                weakest_skills=result["weakest_skills"],
                critical_skill_gaps=result["critical_skill_gaps"],
                skills_meeting_expectations=result["skills_meeting_expectations"],
                skills_requiring_improvement=result["skills_requiring_improvement"],
                summary=result["summary"],
                created_at=now,
                updated_at=now,
            )
            self.db.add(record)
            self.db.commit()
            self.db.refresh(record)

        record_audit_event(
            self.db,
            event_type="skill_gap",
            action="generate_skill_gap_analysis",
            actor=actor.actor,
            session_id=session.id,
            resource_type="skill_gap_analysis",
            resource_id=record.id,
            details={"readiness_score": record.overall_readiness_score},
        )
        return record

    def get_by_session(
        self,
        session_id: str,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> SkillGapAnalysis:
        record = (
            self.db.query(SkillGapAnalysis)
            .filter(SkillGapAnalysis.session_id == session_id)
            .first()
        )
        if not record:
            raise ValueError(f"Skill Gap Analysis for session '{session_id}' not found.")
        enforce_candidate_ownership(
            actor=actor,
            owner_actor=record.owner_actor,
            record_candidate_id=record.candidate_id,
            requested_candidate_id=candidate_id,
        )
        return record

    def get_by_id(
        self,
        analysis_id: str,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> SkillGapAnalysis:
        record = (
            self.db.query(SkillGapAnalysis)
            .filter(SkillGapAnalysis.id == analysis_id)
            .first()
        )
        if not record:
            raise ValueError(f"Skill Gap Analysis '{analysis_id}' not found.")
        enforce_candidate_ownership(
            actor=actor,
            owner_actor=record.owner_actor,
            record_candidate_id=record.candidate_id,
            requested_candidate_id=candidate_id,
        )
        return record

    def get_skill_detail(
        self,
        analysis_id: str,
        skill_name: str,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        record = self.get_by_id(analysis_id, actor, candidate_id=candidate_id)
        for item in (record.skill_breakdown or []):
            if item.get("skill_name", "").lower() == skill_name.strip().lower():
                return item
        raise ValueError(f"Skill '{skill_name}' not found in Skill Gap Analysis '{analysis_id}'.")
