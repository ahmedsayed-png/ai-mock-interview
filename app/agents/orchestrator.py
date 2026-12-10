import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session

from app.agents.report_generator import ReportGenerator
from app.api.schemas.evaluation import FinalReportStructured
from app.api.schemas.interview import (
    CandidateMessageResponse,
    InterviewQuestionResponse,
)
from app.core.config import settings
from app.core.logging import get_logger
from app.core.observability import track_agent_execution
from app.core.security import PromptInjectionGuard, record_audit_event
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.database.repositories.interview_repository import InterviewRepository
from app.graph.checkpointer import get_checkpointer
from app.graph.state import InterviewState

logger = get_logger(__name__)


class InterviewOrchestrator:
    """Orchestrates candidate interactions, LangGraph execution, and persistence."""

    def __init__(self, repository: InterviewRepository, checkpointer: Optional[Any] = None):
        from app.graph.builder import build_interview_graph
        self.repository = repository
        self.checkpointer = checkpointer or get_checkpointer()
        self.graph = build_interview_graph(checkpointer=self.checkpointer)

    def _get_thread_config(self, session_id: str) -> Dict[str, Any]:
        """Generate LangGraph thread configuration isolating session state."""
        return {"configurable": {"thread_id": session_id}}

    def start_interview(self, session_id: str) -> Dict[str, Any]:
        """Start or resume an interview session and retrieve current active question."""
        session = self.repository.get_session_by_id(session_id)
        if not session:
            raise ValueError(f"Session '{session_id}' not found.")

        config = self._get_thread_config(session_id)
        plan_dict = session.interview_plan or {}
        questions = plan_dict.get("questions", [])

        # Check existing checkpoint or prepare initial state
        plan_questions = plan_dict.get("questions", [])
        current_idx = session.current_question_index
        active_q = plan_questions[current_idx] if current_idx < len(plan_questions) else None

        # If already in progress or completed, resume without wiping checkpoint state or re-running last message
        if session.interview_status in ("in_progress", "completed"):
            opening_msg = (
                active_q.get("question_text", "")
                if active_q
                else "Resuming your interview session."
            )
            return {
                "session_id": session_id,
                "interview_status": session.interview_status,
                "current_question_index": current_idx,
                "current_question": active_q,
                "opening_message": opening_msg,
            }

        from app.services.candidate_memory_service import CandidateMemoryService
        from app.services.question_history_service import (
            QuestionHistoryService,
            resolve_question_history_candidate_id,
        )

        memory_profile = CandidateMemoryService(self.repository.db).retrieve_memory(
            candidate_name=session.candidate_name,
            candidate_email=session.candidate_email,
            exclude_session_id=session_id,
            session=session,
        )

        prior_asked_texts: list[str] = []
        history_candidate_id = resolve_question_history_candidate_id(session=session)
        if session.erpnext_job_opening:
            prior_history = QuestionHistoryService(self.repository.db).load_history(
                history_candidate_id,
                session.erpnext_job_opening,
            )
            prior_asked_texts = [row.question_text for row in prior_history if row.question_text]

        initial_state: InterviewState = {
            "session_id": session_id,
            "candidate_name": session.candidate_name,
            "job_role": session.job_role,
            "experience_level": session.experience_level,
            "interview_type": session.interview_type,
            "language": session.language,
            "number_of_questions": len(questions),
            "interview_plan": plan_dict,
            "current_question_index": current_idx,
            "current_question": active_q,
            "candidate_answer": None,
            "follow_up_count": 0,
            "conversation_history": [],
            "question_results": [],
            "skipped_questions": [],
            "completed_questions": [],
            "asked_question_texts": prior_asked_texts,
            "tool_results": [],
            "tool_calls_this_turn": 0,
            "candidate_memory": memory_profile.model_dump(mode="json"),
            "erpnext_job_opening": session.erpnext_job_opening,
            "execution_trace": [],
            "interview_status": "in_progress",
        }

        # Run initialization through graph with live activity tracing
        from app.services.agent_activity_service import (
            AgentActivityEventType,
            AgentActivityService,
            activity_trace_scope,
        )

        with activity_trace_scope(session_id=session_id) as trace_ctx:
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_ctx["trace_id"],
                agent_name="InterviewOrchestrator",
                node_name="START",
                event_type=AgentActivityEventType.GRAPH_STARTED,
                action_name="Start interview session graph",
                safe_input_summary=f"role={session.job_role} questions={len(questions)}",
                decision_summary="Initialized LangGraph session workflow.",
            )
            state_output = self.graph.invoke(initial_state, config=config)

        # Persist initial delivered question in candidate-specific history
        delivered_q = state_output.get("current_question") or active_q
        if delivered_q and session.erpnext_job_opening:
            QuestionHistoryService(self.repository.db).record_delivered_question(
                candidate_id=history_candidate_id,
                job_opening_id=session.erpnext_job_opening,
                session_id=session_id,
                question=delivered_q,
                is_follow_up=False,
            )

        # Update database session status
        session.interview_status = "in_progress"
        self.repository.update_session(session)

        first_msg = ""
        if state_output.get("conversation_history"):
            first_msg = state_output["conversation_history"][-1].get("content", "")

        return {
            "session_id": session_id,
            "interview_status": "in_progress",
            "current_question_index": state_output.get("current_question_index", 0),
            "current_question": state_output.get("current_question"),
            "opening_message": first_msg,
        }

    def process_message(self, session_id: str, candidate_message: str) -> CandidateMessageResponse:
        """Process candidate message through LangGraph and persist state and evaluation results."""
        session = self.repository.get_session_by_id(session_id)
        if not session:
            raise ValueError(f"Session '{session_id}' not found.")

        if session.interview_status == "completed":
            return CandidateMessageResponse(
                response_message="This interview session has already been completed.",
                current_question=None,
                current_question_index=session.current_question_index,
                intent="END",
                interview_status="completed",
                is_completed=True,
            )

        config = self._get_thread_config(session_id)
        plan_dict = session.interview_plan or {}
        plan_questions = plan_dict.get("questions", [])

        # Fetch current active question
        current_idx = session.current_question_index
        active_q = plan_questions[current_idx] if current_idx < len(plan_questions) else None

        # Prompt injection protection & input sanitization
        cleaned_message = PromptInjectionGuard.sanitize(candidate_message)
        is_suspicious, reason = PromptInjectionGuard.inspect(cleaned_message)
        if is_suspicious:
            record_audit_event(
                self.repository.db,
                event_type="security_guard",
                action="prompt_injection_detected",
                actor=session.candidate_name,
                session_id=session_id,
                status_str="blocked" if settings.PROMPT_INJECTION_BLOCK else "flagged",
                details={"reason": reason},
            )
            if settings.PROMPT_INJECTION_BLOCK:
                return CandidateMessageResponse(
                    response_message="Your message could not be processed as an interview response. Please answer the current interview question directly.",
                    current_question=None,
                    current_question_index=current_idx,
                    intent="UNCLEAR",
                    interview_status=session.interview_status,
                    is_completed=False,
                )

        # Build execution input state
        input_state: InterviewState = {
            "session_id": session_id,
            "candidate_name": session.candidate_name,
            "job_role": session.job_role,
            "experience_level": session.experience_level,
            "interview_type": session.interview_type,
            "language": session.language,
            "number_of_questions": session.number_of_questions or len(plan_questions),
            "interview_plan": plan_dict,
            "current_question_index": current_idx,
            "current_question": active_q,
            "candidate_answer": candidate_message,
        }

        # Execute LangGraph workflow with live activity tracing
        from app.services.agent_activity_service import (
            AgentActivityEventType,
            AgentActivityService,
            activity_trace_scope,
        )

        logger.info(f"Invoking graph for session {session_id} with candidate message...")
        with activity_trace_scope(session_id=session_id) as trace_ctx:
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_ctx["trace_id"],
                agent_name="InterviewOrchestrator",
                node_name="START",
                event_type=AgentActivityEventType.GRAPH_STARTED,
                action_name="Process candidate turn",
                safe_input_summary=f"question_index={current_idx} msg_len={len(candidate_message)}",
                decision_summary="Invoked LangGraph workflow for candidate message.",
            )
            output_state = self.graph.invoke(input_state, config=config)

        # Extract results from state
        response_msg = output_state.get("response_message") or "Thank you for your response."
        intent = output_state.get("intent")
        new_status = output_state.get("interview_status", "in_progress")
        new_q_index = output_state.get("current_question_index", current_idx)
        updated_current_q = output_state.get("current_question")
        eval_summary = output_state.get("evaluation_summary")
        question_results = output_state.get("question_results") or []

        # 1. Persist answered question if answered
        if intent == "ANSWER" and active_q:
            # Find matching question in database
            db_questions = self.repository.get_questions_by_session_id(session_id)
            matching_db_q = next((q for q in db_questions if q.question_index == current_idx), None)
            q_id = matching_db_q.id if matching_db_q else active_q.get("question_id", str(uuid.uuid4()))

            tech_eval = output_state.get("technical_evaluation") or {}
            comm_eval = output_state.get("communication_evaluation") or {}

            answer_record = InterviewAnswer(
                session_id=session_id,
                question_id=q_id,
                candidate_answer=candidate_message,
                technical_score=tech_eval.get("score"),
                communication_score=comm_eval.get("score"),
                average_score=output_state.get("average_score"),
                evaluation_data={
                    "technical_evaluation": tech_eval,
                    "communication_evaluation": comm_eval,
                },
                follow_up_count=output_state.get("follow_up_count", 0),
                answer_status="evaluated",
                timestamp=datetime.now(timezone.utc),
            )
            self.repository.save_or_update_answer(answer_record)

            if matching_db_q and matching_db_q.question_status != "answered":
                matching_db_q.question_status = "answered"
                self.repository.update_question(matching_db_q)

        # 2. Persist skipped question if skipped
        elif intent == "SKIP" and active_q:
            db_questions = self.repository.get_questions_by_session_id(session_id)
            matching_db_q = next((q for q in db_questions if q.question_index == current_idx), None)
            if matching_db_q:
                matching_db_q.question_status = "skipped"
                self.repository.update_question(matching_db_q)

        # 3. Handle interview completion and report persistence
        if new_status == "completed":
            session.interview_status = "completed"
            session.completed_at = datetime.now(timezone.utc)

            final_report_dict = output_state.get("final_report")
            if final_report_dict:
                report_entity = EvaluationReport(
                    session_id=session_id,
                    overall_score=final_report_dict.get("overall_score"),
                    technical_score=final_report_dict.get("technical_score"),
                    communication_score=final_report_dict.get("communication_score"),
                    strengths=final_report_dict.get("strengths", []),
                    weaknesses=final_report_dict.get("weaknesses", []),
                    recommendations=final_report_dict.get("recommendations", []),
                    learning_plan=final_report_dict.get("learning_plan"),
                    full_report=final_report_dict.get("summary", ""),
                    created_at=datetime.now(timezone.utc),
                )
                self.repository.save_or_update_report(report_entity)

            # Persist long-term cognitive memory conclusions
            from app.services.candidate_memory_service import CandidateMemoryService

            CandidateMemoryService(self.repository.db).update_memory_after_session(
                session, question_results
            )

        # Sync adapted interview plan and question row if updated by adaptive decision
        updated_plan = output_state.get("interview_plan")
        if updated_plan and updated_plan != session.interview_plan:
            session.interview_plan = updated_plan
            if updated_current_q and new_status != "completed":
                db_questions = self.repository.get_questions_by_session_id(session_id)
                matching_next_q = next(
                    (q for q in db_questions if q.question_index == new_q_index), None
                )
                if matching_next_q and matching_next_q.question_text != updated_current_q.get("question_text"):
                    matching_next_q.question_text = updated_current_q.get("question_text", matching_next_q.question_text)
                    matching_next_q.skill = updated_current_q.get("skill", matching_next_q.skill)
                    matching_next_q.difficulty = updated_current_q.get("difficulty", matching_next_q.difficulty)
                    matching_next_q.question_type = updated_current_q.get("question_type", matching_next_q.question_type)
                    matching_next_q.expected_answer_elements = updated_current_q.get(
                        "expected_answer_elements", matching_next_q.expected_answer_elements
                    )
                    matching_next_q.evaluation_criteria = updated_current_q.get(
                        "evaluation_criteria", matching_next_q.evaluation_criteria
                    )
                    self.repository.update_question(matching_next_q)

        # Update session pointer
        session.current_question_index = new_q_index
        self.repository.update_session(session)

        # Persist newly delivered question or follow-up in candidate-specific history
        if session.erpnext_job_opening and new_status != "completed":
            from app.services.question_history_service import (
                QuestionHistoryService,
                resolve_question_history_candidate_id,
            )

            history_svc = QuestionHistoryService(self.repository.db)
            history_candidate_id = resolve_question_history_candidate_id(session=session)
            is_follow_up_turn = (
                output_state.get("optimizer_decision") == "ASK_TARGETED_FOLLOW_UP"
                or bool(output_state.get("needs_follow_up"))
            )
            fu_text = output_state.get("follow_up_question") or (
                output_state.get("response_message") if is_follow_up_turn else None
            )
            if is_follow_up_turn and fu_text:
                base_q = updated_current_q or active_q or {}
                history_svc.record_delivered_question(
                    candidate_id=history_candidate_id,
                    job_opening_id=session.erpnext_job_opening,
                    session_id=session_id,
                    question={
                        "question_text": fu_text,
                        "skill": base_q.get("skill", ""),
                        "difficulty": base_q.get("difficulty", ""),
                        "question_type": "follow_up",
                    },
                    is_follow_up=True,
                )
            elif new_q_index != current_idx and updated_current_q:
                history_svc.record_delivered_question(
                    candidate_id=history_candidate_id,
                    job_opening_id=session.erpnext_job_opening,
                    session_id=session_id,
                    question=updated_current_q,
                    is_follow_up=False,
                )

        # Trigger ERPNext synchronization upon completion
        if new_status == "completed" and (settings.ERPNEXT_ENABLED or session.erpnext_job_opening):
            try:
                from app.services.erpnext_sync_service import ERPNextSyncService
                ERPNextSyncService(self.repository.db).sync_completed_session(session)
            except Exception as sync_exc:
                logger.warning(f"Post-completion ERPNext sync failed for {session_id}: {sync_exc}")

        # Format question response
        current_q_resp = None
        if updated_current_q and new_status != "completed":
            current_q_resp = InterviewQuestionResponse(
                id=updated_current_q.get("question_id", ""),
                session_id=session_id,
                question_index=updated_current_q.get("question_index", new_q_index),
                question_text=updated_current_q.get("question_text", ""),
                skill=updated_current_q.get("skill", ""),
                difficulty=updated_current_q.get("difficulty", ""),
                question_type=updated_current_q.get("question_type", ""),
                expected_answer_elements=updated_current_q.get("expected_answer_elements"),
                evaluation_criteria=updated_current_q.get("evaluation_criteria"),
                question_status="in_progress",
            )

        return CandidateMessageResponse(
            response_message=response_msg,
            current_question=current_q_resp,
            current_question_index=new_q_index,
            intent=intent,
            interview_status=new_status,
            is_completed=(new_status == "completed"),
            evaluation_summary=eval_summary,
        )

    def end_interview(self, session_id: str) -> EvaluationReport:
        """Force complete an interview and generate final report."""
        session = self.repository.get_session_by_id(session_id)
        if not session:
            raise ValueError(f"Session '{session_id}' not found.")

        # Check existing report
        existing_report = self.repository.get_report_by_session_id(session_id)
        if existing_report:
            return existing_report

        # Synthesize report from answers and plan
        answers = self.repository.get_answers_by_session_id(session_id)
        questions = self.repository.get_questions_by_session_id(session_id)

        question_results = []
        skipped_questions = []

        for q in questions:
            matching_ans = next((a for a in answers if a.question_id == q.id), None)
            if q.question_status == "skipped" or (matching_ans and matching_ans.candidate_answer == "[SKIPPED]"):
                skipped_questions.append(q.question_index)
                question_results.append({
                    "question_index": q.question_index,
                    "question_text": q.question_text,
                    "skill": q.skill,
                    "status": "skipped",
                    "score": 0.0,
                })
            elif matching_ans:
                eval_data = matching_ans.evaluation_data or {}
                tech_eval = eval_data.get("technical_evaluation", {})
                comm_eval = eval_data.get("communication_evaluation", {})
                question_results.append({
                    "question_index": q.question_index,
                    "question_text": q.question_text,
                    "skill": q.skill,
                    "status": "answered",
                    "technical_score": matching_ans.technical_score or 0.0,
                    "communication_score": matching_ans.communication_score or 0.0,
                    "average_score": matching_ans.average_score or 0.0,
                    "candidate_answer": matching_ans.candidate_answer,
                    "strengths": tech_eval.get("strengths", []),
                    "weaknesses": tech_eval.get("weaknesses", []),
                    "follow_up_count": matching_ans.follow_up_count,
                })

        report_gen = ReportGenerator()
        report_data = report_gen.generate_report(
            candidate_name=session.candidate_name,
            job_role=session.job_role,
            experience_level=session.experience_level,
            interview_type=session.interview_type,
            total_questions=session.number_of_questions,
            question_results=question_results,
            skipped_questions=skipped_questions,
        )

        report_entity = EvaluationReport(
            session_id=session_id,
            overall_score=report_data.overall_score,
            technical_score=report_data.technical_score,
            communication_score=report_data.communication_score,
            strengths=report_data.strengths,
            weaknesses=report_data.weaknesses,
            recommendations=report_data.recommendations,
            learning_plan=report_data.learning_plan,
            full_report=report_data.summary,
            created_at=datetime.now(timezone.utc),
        )

        persisted_report = self.repository.save_or_update_report(report_entity)

        session.interview_status = "completed"
        session.completed_at = datetime.now(timezone.utc)
        self.repository.update_session(session)

        if settings.ERPNEXT_ENABLED or session.erpnext_job_opening:
            try:
                from app.services.erpnext_sync_service import ERPNextSyncService
                ERPNextSyncService(self.repository.db).sync_completed_session(session)
            except Exception as sync_exc:
                logger.warning(f"End-interview ERPNext sync failed for {session_id}: {sync_exc}")

        return persisted_report
