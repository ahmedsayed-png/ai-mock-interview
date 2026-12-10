from typing import Any, Dict, List, Optional, Tuple
from app.agents.orchestrator import InterviewOrchestrator
from app.api.schemas.interview import (
    CandidateMessageResponse,
    InterviewHistoryResponse,
    InterviewQuestionResponse,
    InterviewSessionResponse,
)
from app.core.logging import get_logger
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.database.repositories.interview_repository import InterviewRepository

logger = get_logger(__name__)


class SessionService:
    """Service managing session lifecycle, orchestration, and candidate interaction."""

    def __init__(
        self,
        repository: InterviewRepository,
        orchestrator: Optional[InterviewOrchestrator] = None,
    ):
        self.repository = repository
        self.orchestrator = orchestrator or InterviewOrchestrator(repository)

    def get_session(self, session_id: str) -> Optional[InterviewSession]:
        """Fetch session by session_id."""
        return self.repository.get_session_by_id(session_id)

    def list_sessions(
        self,
        limit: int = 20,
        offset: int = 0,
        status: Optional[str] = None,
        candidate_name: Optional[str] = None,
    ) -> Tuple[List[InterviewSession], int]:
        """Fetch paginated interview sessions with optional filters."""
        return self.repository.list_sessions(
            limit=limit,
            offset=offset,
            status=status,
            candidate_name=candidate_name,
        )

    def start_session(self, session_id: str) -> Dict[str, Any]:
        """Start or resume interview session and obtain opening question."""
        return self.orchestrator.start_interview(session_id)

    def process_message(self, session_id: str, message: str) -> CandidateMessageResponse:
        """Process candidate message through orchestrator and LangGraph."""
        return self.orchestrator.process_message(session_id, message)

    def end_session(self, session_id: str) -> EvaluationReport:
        """Terminate interview session early and generate final report."""
        return self.orchestrator.end_interview(session_id)

    def get_history(self, session_id: str) -> InterviewHistoryResponse:
        """Assemble complete chronological conversation and response history."""
        session = self.repository.get_session_by_id(session_id)
        if not session:
            raise ValueError(f"Session '{session_id}' not found.")

        answers = self.repository.get_answers_by_session_id(session_id)
        questions = self.repository.get_questions_by_session_id(session_id)

        # Build conversation turns from questions and answers
        conv_history = []
        completed_count = 0
        skipped_count = 0

        for q in questions:
            # Do not leak future unasked questions during an active in_progress session
            if (
                session.interview_status == "in_progress"
                and q.question_index > session.current_question_index
                and q.question_status not in ("answered", "skipped")
            ):
                continue

            conv_history.append({
                "role": "interviewer",
                "content": q.question_text,
                "question_index": q.question_index,
                "type": "main_question",
            })
            matching_ans = [a for a in answers if a.question_id == q.id]
            for ans in matching_ans:
                conv_history.append({
                    "role": "candidate",
                    "content": ans.candidate_answer,
                    "question_index": q.question_index,
                    "score": ans.average_score,
                })

            if q.question_status == "answered":
                completed_count += 1
            elif q.question_status == "skipped":
                skipped_count += 1

        return InterviewHistoryResponse(
            session_id=session_id,
            candidate_name=session.candidate_name,
            job_role=session.job_role,
            interview_status=session.interview_status,
            conversation_history=conv_history,
            completed_questions_count=completed_count,
            skipped_questions_count=skipped_count,
        )

    def update_session_status(self, session_id: str, new_status: str) -> Optional[InterviewSession]:
        """Update interview session lifecycle status."""
        session = self.repository.get_session_by_id(session_id)
        if not session:
            logger.warning(f"Session {session_id} not found for status update")
            return None
        session.interview_status = new_status
        return self.repository.update_session(session)

    def get_session_questions(self, session_id: str) -> List[InterviewQuestion]:
        """Fetch all planned questions for a given session."""
        return self.repository.get_questions_by_session_id(session_id)
