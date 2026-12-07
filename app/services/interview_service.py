import uuid
from typing import Optional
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

logger = get_logger(__name__)


class InterviewService:
    """Service orchestrating interview planning, persistence, and graph state initialization."""

    def __init__(
        self,
        repository: InterviewRepository,
        planner: Optional[InterviewPlanner] = None,
    ):
        self.repository = repository
        self.planner = planner or InterviewPlanner()

    def create_and_plan_interview(self, request: InterviewCreateRequest) -> InterviewSession:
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

        # 0b. Optional ERPNext Recruitment Context (Job Opening + Designation Skills + Job Applicant)
        erp_opening_id = request.erpnext_job_opening
        erp_applicant_id: Optional[str] = None
        erp_skills: list[str] = []
        if settings.ERPNEXT_ENABLED:
            erp_client = ERPNextClient()
            if erp_client.is_configured:
                try:
                    match = erp_client.match_job_opening(erp_opening_id or request.job_role)
                    if match.get("status") == "matched":
                        erp_opening_id = match.get("job_opening_id")
                        erp_skills = match.get("required_skills", [])
                    if request.candidate_email or request.candidate_name:
                        applicant = erp_client.find_or_create_job_applicant(
                            applicant_name=request.candidate_name,
                            email_id=request.candidate_email,
                            job_opening=erp_opening_id,
                        )
                        erp_applicant_id = applicant.get("name")
                except Exception as exc:
                    logger.warning(f"ERPNext context lookup skipped due to error: {exc}")

        # 1. AI Planning (with latency/cost tracking)
        session_id = str(uuid.uuid4())
        with track_agent_execution("PlannerAgent", session_id=session_id, db=self.repository.db):
            plan: InterviewPlan = self.planner.plan_interview(request)
        plan_dict = plan.model_dump()

        # 2. Persist Session
        session = InterviewSession(
            id=session_id,
            candidate_name=request.candidate_name,
            candidate_email=request.candidate_email,
            chat_session_id=request.chat_session_id,
            job_role=request.job_role,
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

        # 3. Persist Questions
        db_questions = []
        for q in plan.questions:
            db_question = InterviewQuestion(
                id=q.question_id if q.question_id and len(q.question_id) > 2 else str(uuid.uuid4()),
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
            "job_role": request.job_role,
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
            "interview_status": "planned",
            "follow_up_count": 0,
            "candidate_email": request.candidate_email,
            "erpnext_job_opening": erp_opening_id,
            "erpnext_job_applicant": erp_applicant_id,
            "erpnext_required_skills": erp_skills,
        }

        try:
            graph = build_interview_graph()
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
                details={"job_role": request.job_role, "erpnext_job_opening": erp_opening_id},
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
