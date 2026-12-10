from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.api.schemas.evaluation import FinalReportStructured
from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import classify_error_category, get_routed_chat_model, invoke_structured_llm
from app.prompts.report import REPORT_SYSTEM_PROMPT, REPORT_USER_PROMPT
from app.tools.interview_tools import calculate_interview_statistics

logger = get_logger(__name__)


class ReportGenerator:
    """Agent that generates comprehensive, objective final evaluation reports."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        if self._custom_llm is not None:
            return self._custom_llm
        return get_routed_chat_model(
            agent_name="ReportGenerator",
            temperature=0.2,
            requires_structured_output=True,
        )

    def generate_report(
        self,
        candidate_name: str,
        job_role: str,
        experience_level: str,
        interview_type: str,
        total_questions: int,
        question_results: List[Dict[str, Any]],
        skipped_questions: List[int],
    ) -> FinalReportStructured:
        """Calculate statistical ground-truth metrics and invoke LLM for comprehensive synthesis."""
        logger.info(f"Generating final evaluation report for '{candidate_name}' ({job_role})...")

        # 1. Deterministic score calculation from actual results
        completed_evals = [q for q in question_results if q.get("status") == "answered"]
        completed_count = len(completed_evals)
        skipped_count = len(skipped_questions)

        tech_scores = [float(q.get("technical_score", 0.0)) for q in completed_evals]
        comm_scores = [float(q.get("communication_score", 0.0)) for q in completed_evals]
        stats = calculate_interview_statistics.invoke({
            "technical_scores": tech_scores,
            "communication_scores": comm_scores,
            "total_planned_questions": max(1, total_questions),
            "skipped_count": skipped_count,
        })
        avg_tech = float(stats["average_technical_score"])
        avg_comm = float(stats["average_communication_score"])
        overall = float(stats["overall_average_score"])

        if total_questions > 0 and (completed_count + skipped_count) > 0:
            overall = (sum([q.get("average_score", 0.0) for q in completed_evals]) + 0.0 * skipped_count) / total_questions

        evaluations_text = []
        for q in question_results:
            q_idx = q.get("question_index", 0)
            status = q.get("status", "unknown")
            text = q.get("question_text", "")
            skill = q.get("skill", "")
            if status == "answered":
                evaluations_text.append(
                    f"Question {q_idx + 1} ({skill}): \"{text}\"\n"
                    f"  Status: Answered | Tech Score: {q.get('technical_score', 0):.1f} | Comm Score: {q.get('communication_score', 0):.1f}\n"
                    f"  Candidate Answer: {q.get('candidate_answer', '')[:200]}...\n"
                    f"  Strengths: {q.get('strengths', [])}\n"
                    f"  Weaknesses: {q.get('weaknesses', [])}\n"
                    f"  Follow-up count: {q.get('follow_up_count', 0)}"
                )
            elif status == "skipped":
                evaluations_text.append(
                    f"Question {q_idx + 1} ({skill}): \"{text}\"\n"
                    f"  Status: Skipped by candidate | Score: 0.0"
                )

        history_summary = "\n\n".join(evaluations_text) or "No questions answered."

        system_msg = REPORT_SYSTEM_PROMPT.format(
            candidate_name=candidate_name,
            job_role=job_role,
            experience_level=experience_level,
            interview_type=interview_type,
            total_questions=total_questions,
            completed_count=completed_count,
            skipped_count=skipped_count,
            overall_score=overall,
            technical_score=avg_tech,
            communication_score=avg_comm,
            question_evaluations=history_summary,
        )

        user_msg = REPORT_USER_PROMPT.format(candidate_name=candidate_name)

        messages = [
            SystemMessage(content=system_msg),
            HumanMessage(content=user_msg),
        ]

        self.last_trace: Optional[Dict[str, Any]] = None
        try:
            llm = self._get_llm()
            report_out, trace_meta = invoke_structured_llm(
                llm,
                FinalReportStructured,
                messages,
                agent_name="ReportGenerator",
            )
            self.last_trace = trace_meta
            report_out.overall_score = round(overall, 1)
            report_out.technical_score = round(avg_tech, 1)
            report_out.communication_score = round(avg_comm, 1)
            return report_out
        except Exception as exc:
            err_cat = classify_error_category(exc)
            self.last_trace = {
                "agent": "ReportGenerator",
                "status": err_cat,
                "attempts": 1,
                "latency_ms": 0.0,
                "prompt_tokens": None,
                "completion_tokens": None,
                "tokens_available": False,
                "error_category": err_cat,
                "error": str(exc)[:180],
            }
            logger.error(f"Failed to generate structured final report ({err_cat}): {exc}", exc_info=True)
            return FinalReportStructured(
                summary=f"Interview completed for {candidate_name} as {job_role}. {completed_count} questions completed, {skipped_count} skipped.",
                overall_score=round(overall, 1),
                technical_score=round(avg_tech, 1),
                communication_score=round(avg_comm, 1),
                problem_solving_assessment="Evaluated during the interview session.",
                strengths=["Completed the mock interview session"],
                weaknesses=["Identified gaps in skipped or low-scoring questions"],
                skill_analysis=[],
                question_performance=[],
                recommendations=["Review the target skills outlined in the interview plan."],
                learning_plan={"step_1": "Study foundational materials in targeted skills"},
                suggested_revision_topics=[q.get("skill", "General") for q in question_results],
                final_feedback="Thank you for completing this mock interview session.",
            )
