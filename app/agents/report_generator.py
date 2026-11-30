from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from app.api.schemas.evaluation import FinalReportStructured
from app.core.config import settings
from app.core.logging import get_logger
from app.prompts.report import REPORT_SYSTEM_PROMPT, REPORT_USER_PROMPT

logger = get_logger(__name__)


class ReportGenerator:
    """Agent that generates comprehensive, objective final evaluation reports."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        if self._custom_llm is not None:
            return self._custom_llm
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured for ReportGenerator.")
        return ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=0.2,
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

        if completed_evals:
            tech_scores = [q.get("technical_score", 0.0) for q in completed_evals]
            comm_scores = [q.get("communication_score", 0.0) for q in completed_evals]
            avg_tech = sum(tech_scores) / len(tech_scores)
            avg_comm = sum(comm_scores) / len(comm_scores)
            overall = (avg_tech + avg_comm) / 2.0
        else:
            avg_tech = 0.0
            avg_comm = 0.0
            overall = 0.0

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

        llm = self._get_llm()
        structured_llm = llm.with_structured_output(FinalReportStructured)

        try:
            report_out = structured_llm.invoke(messages)
            if isinstance(report_out, FinalReportStructured):
                report_out.overall_score = round(overall, 1)
                report_out.technical_score = round(avg_tech, 1)
                report_out.communication_score = round(avg_comm, 1)
                return report_out
            if isinstance(report_out, dict):
                report_out = FinalReportStructured.model_validate(report_out)
                report_out.overall_score = round(overall, 1)
                report_out.technical_score = round(avg_tech, 1)
                report_out.communication_score = round(avg_comm, 1)
                return report_out

            raise ValueError(f"Unexpected report output type: {type(report_out)}")
        except Exception as exc:
            logger.error(f"Failed to generate structured final report: {exc}", exc_info=True)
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
