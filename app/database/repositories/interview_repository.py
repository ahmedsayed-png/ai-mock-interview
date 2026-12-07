from typing import List, Optional, Tuple
from sqlalchemy.orm import Session, joinedload
from app.database.models.interview_session import InterviewSession
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.evaluation_report import EvaluationReport
from app.core.logging import get_logger

logger = get_logger(__name__)


class InterviewRepository:
    """Repository managing persistence and retrieval of interview domain entities."""

    def __init__(self, db: Session):
        self.db = db

    def create_session(self, session: InterviewSession) -> InterviewSession:
        """Persist a new interview session."""
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def get_session_by_id(self, session_id: str) -> Optional[InterviewSession]:
        """Retrieve interview session with eager-loaded questions, answers, and report."""
        return (
            self.db.query(InterviewSession)
            .options(
                joinedload(InterviewSession.questions),
                joinedload(InterviewSession.answers),
                joinedload(InterviewSession.report),
            )
            .filter(InterviewSession.id == session_id)
            .first()
        )

    def list_sessions(
        self,
        limit: int = 20,
        offset: int = 0,
        status: Optional[str] = None,
        candidate_name: Optional[str] = None,
    ) -> Tuple[List[InterviewSession], int]:
        """Retrieve paginated interview sessions with optional filtering and total count."""
        query = self.db.query(InterviewSession)

        if status:
            query = query.filter(InterviewSession.interview_status == status)
        if candidate_name:
            query = query.filter(InterviewSession.candidate_name.ilike(f"%{candidate_name}%"))

        total = query.count()
        sessions = (
            query.order_by(InterviewSession.created_at.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return sessions, total

    def update_session(self, session: InterviewSession) -> InterviewSession:
        """Update existing interview session."""
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def get_active_session_by_chat_id(self, chat_session_id: str) -> Optional[InterviewSession]:
        """Return an active (planned/ready/in_progress) session for a chat_session_id to prevent duplicates."""
        return (
            self.db.query(InterviewSession)
            .filter(
                InterviewSession.chat_session_id == chat_session_id,
                InterviewSession.interview_status.in_(["planned", "ready", "in_progress"]),
            )
            .order_by(InterviewSession.created_at.desc())
            .first()
        )

    def create_questions(self, questions: List[InterviewQuestion]) -> List[InterviewQuestion]:
        """Bulk persist interview questions."""
        self.db.add_all(questions)
        self.db.commit()
        for q in questions:
            self.db.refresh(q)
        return questions

    def get_questions_by_session_id(self, session_id: str) -> List[InterviewQuestion]:
        """Retrieve questions for a session ordered by question_index."""
        return (
            self.db.query(InterviewQuestion)
            .filter(InterviewQuestion.session_id == session_id)
            .order_by(InterviewQuestion.question_index.asc())
            .all()
        )

    def get_question_by_id(self, question_id: str) -> Optional[InterviewQuestion]:
        """Retrieve single question by its ID."""
        return self.db.query(InterviewQuestion).filter(InterviewQuestion.id == question_id).first()

    def update_question(self, question: InterviewQuestion) -> InterviewQuestion:
        """Update question status or content."""
        self.db.add(question)
        self.db.commit()
        self.db.refresh(question)
        return question

    def create_answer(self, answer: InterviewAnswer) -> InterviewAnswer:
        """Persist candidate answer."""
        self.db.add(answer)
        self.db.commit()
        self.db.refresh(answer)
        return answer

    def get_answers_by_session_id(self, session_id: str) -> List[InterviewAnswer]:
        """Retrieve all answers recorded for an interview session."""
        return (
            self.db.query(InterviewAnswer)
            .filter(InterviewAnswer.session_id == session_id)
            .order_by(InterviewAnswer.timestamp.asc())
            .all()
        )

    def save_or_update_answer(self, answer: InterviewAnswer) -> InterviewAnswer:
        """Idempotently persist or update candidate answer to prevent duplicates while preserving history."""
        existing = (
            self.db.query(InterviewAnswer)
            .filter(
                InterviewAnswer.session_id == answer.session_id,
                InterviewAnswer.question_id == answer.question_id,
            )
            .first()
        )
        if existing:
            # Preserve previous answers in evaluation_data history
            prev_turns = list((existing.evaluation_data or {}).get("previous_answers") or [])
            prev_turns.append({
                "candidate_answer": existing.candidate_answer,
                "technical_score": existing.technical_score,
                "communication_score": existing.communication_score,
                "average_score": existing.average_score,
                "timestamp": str(existing.timestamp),
            })
            eval_payload = dict(answer.evaluation_data or {})
            eval_payload["previous_answers"] = prev_turns

            existing.candidate_answer = answer.candidate_answer
            existing.technical_score = answer.technical_score
            existing.communication_score = answer.communication_score
            existing.average_score = answer.average_score
            existing.evaluation_data = eval_payload
            existing.follow_up_count = answer.follow_up_count
            existing.answer_status = answer.answer_status
            existing.timestamp = answer.timestamp
            self.db.commit()
            self.db.refresh(existing)
            return existing

        self.db.add(answer)
        self.db.commit()
        self.db.refresh(answer)
        return answer

    def create_report(self, report: EvaluationReport) -> EvaluationReport:
        """Persist final evaluation report."""
        self.db.add(report)
        self.db.commit()
        self.db.refresh(report)
        return report

    def save_or_update_report(self, report: EvaluationReport) -> EvaluationReport:
        """Idempotently save or update final evaluation report."""
        existing = (
            self.db.query(EvaluationReport)
            .filter(EvaluationReport.session_id == report.session_id)
            .first()
        )
        if existing:
            existing.overall_score = report.overall_score
            existing.technical_score = report.technical_score
            existing.communication_score = report.communication_score
            existing.strengths = report.strengths
            existing.weaknesses = report.weaknesses
            existing.recommendations = report.recommendations
            existing.learning_plan = report.learning_plan
            existing.full_report = report.full_report
            self.db.commit()
            self.db.refresh(existing)
            return existing

        self.db.add(report)
        self.db.commit()
        self.db.refresh(report)
        return report

    def get_report_by_session_id(self, session_id: str) -> Optional[EvaluationReport]:
        """Retrieve evaluation report for a session."""
        return (
            self.db.query(EvaluationReport)
            .filter(EvaluationReport.session_id == session_id)
            .first()
        )
