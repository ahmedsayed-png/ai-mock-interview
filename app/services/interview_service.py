import uuid
from typing import Any, List, Optional
import httpx
from sqlalchemy.orm import Session

from app.agents.planner import InterviewPlanner
from app.api.schemas.interview import InterviewCreateRequest, InterviewPlan
from app.core.config import settings
from app.core.logging import get_logger
from app.core.observability import track_agent_execution
from app.core.security import record_audit_event
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.database.repositories.interview_repository import InterviewRepository
from app.graph.builder import build_interview_graph
from app.graph.state import InterviewState
from app.integrations.erpnext.client import ERPNextClient
from app.services.job_profile_service import RichJobProfile, build_rich_job_profile
from app.services.question_history_service import (
    QuestionHistoryService,
    resolve_question_history_candidate_id,
)

logger = get_logger(__name__)


class InvalidJobOpeningError(Exception):
    """Raised when an interview is requested without a valid, active ERPNext Job Opening."""


class ERPNextUnavailableError(Exception):
    """Raised when ERPNext cannot be reached to validate the requested Job Opening."""


class InterviewService:
    """Service orchestrating interview planning, persistence, and graph state initialization."""

    def __init__(
        self,
        repository: InterviewRepository,
        planner: Optional[InterviewPlanner] = None,
    ):
        self.repository = repository
        self.planner = planner or InterviewPlanner()

    def create_and_plan_interview(
        self,
        request: InterviewCreateRequest,
        actor: Optional[Any] = None,
    ) -> InterviewSession:
        """Execute complete interview setup:

        1. Generate tailored interview plan via AI planner
        2. Persist InterviewSession entity
        3. Persist planned InterviewQuestion entities
        4. Initialize and run LangGraph initialization flow
        5. Update session state to ready for candidate interaction
        """
        logger.info(f"Initiating interview planning for candidate '{request.candidate_name}' ({request.job_role})")

        # 0. Prevent duplicate active sessions for the same chat_session_id
        if request.chat_session_id:
            existing_active = self.repository.get_active_session_by_chat_id(request.chat_session_id)
            if existing_active:
                logger.info(
                    f"Returning existing active session '{existing_active.id}' for chat_session_id='{request.chat_session_id}'"
                )
                return existing_active

        # 0b. Mandatory ERPNext Job Opening validation & Rich Skill Profile loading
        erp_opening_id = (request.erpnext_job_opening or "").strip()
        if not erp_opening_id:
            raise InvalidJobOpeningError(
                "An active ERPNext Job Opening ID (erpnext_job_opening) is required. "
                "Arbitrary free-text job titles are not accepted."
            )

        if not settings.ERPNEXT_ENABLED:
            raise ERPNextUnavailableError(
                "ERPNext integration is disabled; cannot validate the requested Job Opening."
            )

        erp_client = ERPNextClient()
        if not erp_client.is_configured:
            raise ERPNextUnavailableError(
                "ERPNext integration is not configured; cannot validate the requested Job Opening."
            )

        try:
            opening = erp_client.get_job_opening(erp_opening_id)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise InvalidJobOpeningError(
                    f"ERPNext Job Opening '{erp_opening_id}' was not found."
                ) from exc
            raise ERPNextUnavailableError(
                f"ERPNext returned HTTP {exc.response.status_code} while validating Job Opening '{erp_opening_id}'."
            ) from exc
        except Exception as exc:
            raise ERPNextUnavailableError(
                f"ERPNext is currently unavailable; cannot validate Job Opening '{erp_opening_id}': {exc}"
            ) from exc

        opening_status = str(opening.get("status") or "").strip()
        if opening_status.lower() != "open":
            raise InvalidJobOpeningError(
                f"ERPNext Job Opening '{erp_opening_id}' is not active/open (status='{opening_status or 'Unknown'}')."
            )

        designation_skills: List[str] = []
        designation_name = opening.get("designation")
        if designation_name:
            try:
                des_doc = erp_client.get_designation(designation_name)
                designation_skills = [
                    row.get("skill")
                    for row in (des_doc.get("skills") or [])
                    if isinstance(row, dict) and row.get("skill")
                ]
            except Exception as exc:
                logger.debug(f"Optional designation skill lookup skipped for '{designation_name}': {exc}")

        profile: RichJobProfile = build_rich_job_profile(opening, designation_skills=designation_skills)
        erp_opening_id = profile.job_opening_id
        effective_job_role = profile.job_title
        erp_skills = list(
            dict.fromkeys(profile.technical_skills + profile.soft_skills + profile.tools)
        )

        erp_applicant_id: Optional[str] = None
        if request.candidate_email or request.candidate_name:
            try:
                applicant = erp_client.find_or_create_job_applicant(
                    applicant_name=request.candidate_name,
                    email_id=request.candidate_email,
                    job_opening=erp_opening_id,
                )
                erp_applicant_id = applicant.get("name")
            except Exception as exc:
                logger.warning(f"ERPNext Job Applicant sync skipped due to error: {exc}")

        # 0c. Load persistent candidate-specific question history for this Job Opening
        actor_id = (
            str(actor.actor).strip()
            if actor is not None
            and getattr(actor, "authenticated", False)
            and getattr(actor, "actor", None)
            and str(actor.actor).strip().lower() != "anonymous"
            else None
        )
        history_candidate_id = resolve_question_history_candidate_id(
            candidate_name=request.candidate_name,
            verified_user_id=actor_id,
        )
        history_svc = QuestionHistoryService(self.repository.db)
        prior_history = history_svc.load_history(history_candidate_id, erp_opening_id)
        excluded_questions = [row.question_text for row in prior_history if row.question_text]
        coverage = history_svc.compute_competency_coverage(prior_history, profile.technical_skills)
        uncovered_skills = coverage.get("uncovered_skills", [])

        # 1. AI Planning (with latency/cost tracking)
        session_id = str(uuid.uuid4())
        with track_agent_execution("PlannerAgent", session_id=session_id, db=self.repository.db):
            plan: InterviewPlan = self.planner.plan_interview(
                request,
                job_profile=profile,
                excluded_questions=excluded_questions,
                uncovered_skills=uncovered_skills,
            )
        plan_dict = plan.model_dump()
        plan_dict["_job_profile"] = profile.model_dump(mode="json")
        if actor_id:
            plan_dict["_identity"] = {
                "actor_id": actor_id,
                "authenticated": True,
            }

        # 2. Persist Session
        session = InterviewSession(
            id=session_id,
            candidate_name=request.candidate_name,
            candidate_email=request.candidate_email,
            chat_session_id=request.chat_session_id,
            job_role=effective_job_role,
            experience_level=request.experience_level.value,
            interview_type=request.interview_type.value,
            language=request.language,
            number_of_questions=len(plan.questions),
            interview_duration=request.interview_duration or plan.estimated_duration_minutes,
            interview_plan=plan_dict,
            current_question_index=0,
            interview_status="planned",
            erpnext_job_opening=erp_opening_id,
            erpnext_job_applicant=erp_applicant_id,
            erpnext_sync_status="pending" if (erp_opening_id or erp_applicant_id) else "not_applicable",
        )
        persisted_session = self.repository.create_session(session)

        # 3. Persist Questions (always use a globally unique UUID primary key to avoid LLM id collisions like 'Q-001')
        db_questions = []
        for q in plan.questions:
            db_question = InterviewQuestion(
                id=str(uuid.uuid4()),
                session_id=session_id,
                question_index=q.question_index,
                question_text=q.question_text,
                skill=q.skill,
                difficulty=q.difficulty,
                question_type=q.question_type,
                expected_answer_elements=q.expected_answer_elements,
                evaluation_criteria=q.evaluation_criteria,
                question_status="pending",
            )
            db_questions.append(db_question)

        self.repository.create_questions(db_questions)
        logger.info(f"Persisted {len(db_questions)} questions for session {session_id}")

        # 4. Initialize LangGraph State
        initial_state: InterviewState = {
            "session_id": session_id,
            "candidate_name": request.candidate_name,
            "job_role": effective_job_role,
            "experience_level": request.experience_level.value,
            "interview_type": request.interview_type.value,
            "language": request.language,
            "number_of_questions": len(plan.questions),
            "interview_plan": plan_dict,
            "current_question_index": 0,
            "current_question": plan.questions[0].model_dump() if plan.questions else None,
            "conversation_history": [],
            "question_results": [],
            "skipped_questions": [],
            "asked_question_texts": excluded_questions,
            "interview_status": "planned",
            "follow_up_count": 0,
            "candidate_email": request.candidate_email,
            "erpnext_job_opening": erp_opening_id,
            "erpnext_job_applicant": erp_applicant_id,
            "erpnext_required_skills": erp_skills,
        }

        try:
            from app.services.agent_activity_service import (
                AgentActivityEventType,
                AgentActivityService,
                activity_trace_scope,
            )

            graph = build_interview_graph()
            with activity_trace_scope(session_id=session_id) as trace_ctx:
                AgentActivityService.emit(
                    session_id=session_id,
                    trace_id=trace_ctx["trace_id"],
                    agent_name="InterviewPlanner",
                    node_name="create_and_plan",
                    event_type=AgentActivityEventType.TOOL_CALL_COMPLETED,
                    tool_name="erpnext_job_opening_lookup",
                    action_name="Retrieve ERPNext Job Opening profile",
                    safe_input_summary=f"opening={erp_opening_id}",
                    safe_output_summary=f"Resolved {profile.job_title} ({len(profile.technical_skills)} skills)",
                    decision_summary="Retrieved official job requirements from ERPNext before planning.",
                )
                AgentActivityService.emit(
                    session_id=session_id,
                    trace_id=trace_ctx["trace_id"],
                    agent_name="MemoryChecker",
                    node_name="question_history_check",
                    event_type=AgentActivityEventType.MEMORY_CHECKED,
                    action_name="Check candidate question history",
                    safe_output_summary=f"prior_questions={len(excluded_questions)} uncovered_skills={len(uncovered_skills)}",
                    decision_summary="Checked candidate/job-opening question history to prevent repeats.",
                )
                AgentActivityService.emit(
                    session_id=session_id,
                    trace_id=trace_ctx["trace_id"],
                    agent_name="InterviewPlanner",
                    node_name="plan_interview",
                    event_type=AgentActivityEventType.NODE_COMPLETED,
                    action_name="Generate structured interview plan",
                    safe_output_summary=f"Planned {len(plan.questions)} questions across {len(plan.target_skills)} skills",
                    decision_summary="Generated tailored interview plan using selected ERPNext job profile.",
                )
                graph_output = graph.invoke(initial_state)
            logger.info(
                f"LangGraph initialization executed successfully for session {session_id}. "
                f"Status: {graph_output.get('interview_status')}"
            )
            persisted_session.interview_status = "ready"
            self.repository.update_session(persisted_session)
            record_audit_event(
                self.repository.db,
                event_type="interview_lifecycle",
                action="session_created",
                actor=request.candidate_name,
                session_id=session_id,
                resource_type="InterviewSession",
                resource_id=session_id,
                status_str="ready",
                details={"job_role": effective_job_role, "erpnext_job_opening": erp_opening_id},
            )
        except Exception as exc:
            logger.error(f"LangGraph initialization encountered an error: {exc}", exc_info=True)
            # Retain session in planned state
            persisted_session.interview_status = "planned"
            self.repository.update_session(persisted_session)

        # Retrieve fully hydrated session
        return self.repository.get_session_by_id(session_id) or persisted_session

    def get_interview(self, session_id: str) -> Optional[InterviewSession]:
        """Fetch interview session by ID."""
        return self.repository.get_session_by_id(session_id)
