"""Cross-session Cognitive Memory service for long-term candidate intelligence."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.security import ActorContext
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.governance import AuditLog
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.database.models.learning_roadmap import LearningRoadmap
from app.database.models.skill_gap import SkillGapAnalysis

logger = get_logger(__name__)


class InferredConclusion(BaseModel):
    """Explicitly labeled inferred conclusion backed by observed evidence."""
    statement: str
    evidence_type: str
    evidence_count: int = Field(ge=1)
    confidence: float = Field(ge=0.0, le=1.0)


class TrustedCandidateIdentity(BaseModel):
    """Canonical trusted identity for cross-session memory isolation."""
    canonical_key: Optional[str] = None
    actor_id: Optional[str] = None
    authenticated: bool = False
    cross_session_enabled: bool = False
    reason: str = "unauthenticated"


class CandidateMemoryProfile(BaseModel):
    """Structured long-term candidate memory separating observed facts from inferred conclusions."""
    candidate_key: str
    cross_session_enabled: bool = False
    prior_sessions_count: int = 0
    # Observed facts (directly from persisted records)
    demonstrated_competencies: List[str] = Field(default_factory=list)
    repeated_weaknesses: List[str] = Field(default_factory=list)
    previously_asked_topics: List[str] = Field(default_factory=list)
    previously_asked_questions: List[str] = Field(default_factory=list)
    historical_scores: List[float] = Field(default_factory=list)
    historical_performance_trend: str = "no_history"
    career_objectives: List[str] = Field(default_factory=list)
    learning_progress: List[str] = Field(default_factory=list)
    # Inferred conclusions (derived from observed facts)
    inferred_conclusions: List[InferredConclusion] = Field(default_factory=list)


def build_candidate_key(
    verified_user_id: Optional[str] = None,
) -> Optional[str]:
    """Build an isolated canonical candidate key strictly from a verified immutable user ID."""
    if verified_user_id and verified_user_id.strip() and verified_user_id.strip().lower() != "anonymous":
        return f"uid:{verified_user_id.strip()}"
    return None


def resolve_trusted_candidate_identity(
    actor: Optional[ActorContext] = None,
    verified_user_id: Optional[str] = None,
    session: Optional[InterviewSession] = None,
) -> TrustedCandidateIdentity:
    """Resolve trusted candidate identity; disable cross-session memory if unauthenticated."""
    if verified_user_id and verified_user_id.strip() and verified_user_id.strip().lower() != "anonymous":
        uid = verified_user_id.strip()
        return TrustedCandidateIdentity(
            canonical_key=f"uid:{uid}",
            actor_id=uid,
            authenticated=True,
            cross_session_enabled=True,
            reason="verified_user_id",
        )

    if actor is not None and actor.authenticated and actor.actor and actor.actor.strip().lower() != "anonymous":
        uid = actor.actor.strip()
        return TrustedCandidateIdentity(
            canonical_key=f"uid:{uid}",
            actor_id=uid,
            authenticated=True,
            cross_session_enabled=True,
            reason="authenticated_actor",
        )

    if session is not None and isinstance(session.interview_plan, dict):
        ident = session.interview_plan.get("_identity")
        if (
            isinstance(ident, dict)
            and ident.get("authenticated") is True
            and ident.get("actor_id")
            and str(ident["actor_id"]).strip().lower() != "anonymous"
        ):
            uid = str(ident["actor_id"]).strip()
            return TrustedCandidateIdentity(
                canonical_key=f"uid:{uid}",
                actor_id=uid,
                authenticated=True,
                cross_session_enabled=True,
                reason="session_authenticated_actor",
            )

    return TrustedCandidateIdentity(
        canonical_key=None,
        actor_id=None,
        authenticated=False,
        cross_session_enabled=False,
        reason="unauthenticated_or_missing_identity",
    )


class CandidateMemoryService:
    """Retrieves and updates isolated long-term cognitive memory across interviews."""

    def __init__(self, db: Optional[Session]):
        self.db = db

    def retrieve_memory(
        self,
        candidate_name: str = "",
        candidate_email: Optional[str] = None,
        exclude_session_id: Optional[str] = None,
        trusted_identity: Optional[TrustedCandidateIdentity] = None,
        actor: Optional[ActorContext] = None,
        verified_user_id: Optional[str] = None,
        session: Optional[InterviewSession] = None,
    ) -> CandidateMemoryProfile:
        """Retrieve isolated cross-session memory only for a trusted authenticated candidate."""
        identity = trusted_identity or resolve_trusted_candidate_identity(
            actor=actor,
            verified_user_id=verified_user_id,
            session=session,
        )
        if not identity.cross_session_enabled or not identity.canonical_key:
            return CandidateMemoryProfile(
                candidate_key="ephemeral:unauthenticated",
                cross_session_enabled=False,
            )

        candidate_key = identity.canonical_key
        if self.db is None:
            return CandidateMemoryProfile(
                candidate_key=candidate_key,
                cross_session_enabled=True,
            )

        try:
            query = self.db.query(InterviewSession)
            if exclude_session_id:
                query = query.filter(InterviewSession.id != exclude_session_id)

            all_candidates = query.order_by(InterviewSession.created_at.asc()).all()
            prior_sessions = [
                s
                for s in all_candidates
                if isinstance(s.interview_plan, dict)
                and isinstance(s.interview_plan.get("_identity"), dict)
                and s.interview_plan["_identity"].get("authenticated") is True
                and s.interview_plan["_identity"].get("actor_id") == identity.actor_id
            ][-20:]

            if not prior_sessions:
                return CandidateMemoryProfile(
                    candidate_key=candidate_key,
                    cross_session_enabled=True,
                )

            session_ids = [s.id for s in prior_sessions]
            career_objectives: List[str] = []
            for s in prior_sessions:
                if s.job_role and s.job_role not in career_objectives:
                    career_objectives.append(s.job_role)

            # Observed scores from completed evaluation reports
            reports = (
                self.db.query(EvaluationReport)
                .filter(EvaluationReport.session_id.in_(session_ids))
                .order_by(EvaluationReport.created_at.asc())
                .all()
            )
            historical_scores = [
                round(float(r.overall_score), 2)
                for r in reports
                if r.overall_score is not None
            ]

            trend = "stable"
            if len(historical_scores) >= 2:
                delta = historical_scores[-1] - historical_scores[0]
                if delta >= 0.8:
                    trend = "improving"
                elif delta <= -0.8:
                    trend = "declining"
            elif not historical_scores:
                trend = "no_history"

            # Observed competencies, weaknesses, and asked topics from questions & answers
            questions = (
                self.db.query(InterviewQuestion)
                .filter(InterviewQuestion.session_id.in_(session_ids))
                .all()
            )
            q_by_id = {q.id: q for q in questions}
            asked_questions: List[str] = []
            asked_topics: List[str] = []
            for q in questions:
                if q.question_text and q.question_text not in asked_questions:
                    asked_questions.append(q.question_text)
                if q.skill and q.skill not in asked_topics:
                    asked_topics.append(q.skill)

            answers = (
                self.db.query(InterviewAnswer)
                .filter(InterviewAnswer.session_id.in_(session_ids))
                .all()
            )
            strong_skills: Dict[str, int] = {}
            weak_skills: Dict[str, int] = {}
            for ans in answers:
                q = q_by_id.get(ans.question_id)
                skill = (q.skill or "").strip() if q else ""
                if not skill or ans.technical_score is None:
                    continue
                if ans.technical_score >= 7.5:
                    strong_skills[skill] = strong_skills.get(skill, 0) + 1
                elif ans.technical_score < 6.0:
                    weak_skills[skill] = weak_skills.get(skill, 0) + 1

            demonstrated = [s for s, _ in sorted(strong_skills.items(), key=lambda x: -x[1])]
            repeated_weak = [s for s, cnt in weak_skills.items() if cnt >= 2]
            if not repeated_weak:
                repeated_weak = [s for s, _ in weak_skills.items()]

            # Observed skill gaps & learning roadmaps (strictly scoped to candidate's prior sessions)
            gaps = (
                self.db.query(SkillGapAnalysis)
                .filter(SkillGapAnalysis.session_id.in_(session_ids))
                .order_by(SkillGapAnalysis.created_at.desc())
                .limit(5)
                .all()
            )
            for g in gaps:
                if g.job_role and g.job_role not in career_objectives:
                    career_objectives.append(g.job_role)
                for ms in (g.skills_requiring_improvement or []):
                    if isinstance(ms, str) and ms not in repeated_weak:
                        repeated_weak.append(ms)

            roadmaps = (
                self.db.query(LearningRoadmap)
                .filter(LearningRoadmap.session_id.in_(session_ids))
                .order_by(LearningRoadmap.created_at.desc())
                .limit(3)
                .all()
            )
            learning_progress: List[str] = []
            for rm in roadmaps:
                role_label = getattr(rm, "job_role", None) or getattr(rm, "title", None) or "target role"
                pct = getattr(rm, "completion_percentage", None)
                if pct is not None:
                    learning_progress.append(f"Roadmap for {role_label} ({pct:.0f}% complete)")
                else:
                    learning_progress.append(f"Active roadmap for {role_label}")

            # Persisted inferred conclusions from AuditLog
            inferred: List[InferredConclusion] = []
            mem_logs = (
                self.db.query(AuditLog)
                .filter(
                    AuditLog.event_type == "cognitive_memory",
                    AuditLog.resource_type == "candidate",
                    AuditLog.resource_id == candidate_key,
                )
                .order_by(AuditLog.created_at.desc())
                .limit(10)
                .all()
            )
            seen_statements: set[str] = set()
            for log in mem_logs:
                for item in (log.details or {}).get("inferred_conclusions", []):
                    stmt = item.get("statement", "")
                    if stmt and stmt not in seen_statements:
                        seen_statements.add(stmt)
                        inferred.append(InferredConclusion(**item))

            return CandidateMemoryProfile(
                candidate_key=candidate_key,
                cross_session_enabled=True,
                prior_sessions_count=len(prior_sessions),
                demonstrated_competencies=demonstrated[:10],
                repeated_weaknesses=repeated_weak[:10],
                previously_asked_topics=asked_topics[:15],
                previously_asked_questions=asked_questions[-20:],
                historical_scores=historical_scores[-10:],
                historical_performance_trend=trend,
                career_objectives=career_objectives[:5],
                learning_progress=learning_progress[:5],
                inferred_conclusions=inferred[:6],
            )
        except Exception as exc:
            logger.warning(f"Failed to retrieve cognitive memory for '{candidate_key}': {exc}")
            return CandidateMemoryProfile(candidate_key=candidate_key, cross_session_enabled=True)

    def update_memory_after_session(
        self,
        session: InterviewSession,
        question_results: List[Dict[str, Any]],
        trusted_identity: Optional[TrustedCandidateIdentity] = None,
        actor: Optional[ActorContext] = None,
        verified_user_id: Optional[str] = None,
    ) -> List[InferredConclusion]:
        """Derive evidence-backed conclusions and persist only for a trusted authenticated candidate."""
        identity = trusted_identity or resolve_trusted_candidate_identity(
            actor=actor,
            verified_user_id=verified_user_id,
            session=session,
        )
        if (
            not identity.cross_session_enabled
            or not identity.canonical_key
            or self.db is None
            or not question_results
        ):
            return []

        candidate_key = identity.canonical_key
        strong: Dict[str, int] = {}
        weak: Dict[str, int] = {}
        for r in question_results:
            skill = (r.get("skill") or "").strip()
            t_score = r.get("technical_score")
            if not skill or t_score is None:
                continue
            if float(t_score) >= 7.5:
                strong[skill] = strong.get(skill, 0) + 1
            elif float(t_score) < 6.0:
                weak[skill] = weak.get(skill, 0) + 1

        new_conclusions: List[InferredConclusion] = []
        for skill, cnt in strong.items():
            new_conclusions.append(
                InferredConclusion(
                    statement=f"Demonstrated proficiency in {skill} during {session.job_role} interview.",
                    evidence_type="observed_technical_score_ge_7.5",
                    evidence_count=cnt,
                    confidence=min(0.95, 0.7 + 0.1 * cnt),
                )
            )
        for skill, cnt in weak.items():
            new_conclusions.append(
                InferredConclusion(
                    statement=f"Needs reinforcement in {skill} based on {session.job_role} interview performance.",
                    evidence_type="observed_technical_score_lt_6.0",
                    evidence_count=cnt,
                    confidence=min(0.95, 0.65 + 0.1 * cnt),
                )
            )

        if not new_conclusions:
            return []

        # Avoid storing redundant identical conclusions already logged for this candidate
        existing_logs = (
            self.db.query(AuditLog)
            .filter(
                AuditLog.event_type == "cognitive_memory",
                AuditLog.resource_type == "candidate",
                AuditLog.resource_id == candidate_key,
            )
            .all()
        )
        existing_statements = {
            item.get("statement", "")
            for log in existing_logs
            for item in (log.details or {}).get("inferred_conclusions", [])
        }
        deduped = [c for c in new_conclusions if c.statement not in existing_statements]
        if not deduped:
            return []

        try:
            log = AuditLog(
                id=str(uuid.uuid4()),
                event_type="cognitive_memory",
                actor="adaptive_agent",
                session_id=session.id,
                resource_type="candidate",
                resource_id=candidate_key,
                action="update_memory",
                status="success",
                details={
                    "inferred_conclusions": [c.model_dump() for c in deduped],
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            self.db.add(log)
            self.db.commit()
        except Exception as exc:
            logger.warning(f"Failed to persist cognitive memory update: {exc}")
            try:
                self.db.rollback()
            except Exception:
                pass
        return deduped
