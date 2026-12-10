from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.api.schemas.evaluation import TechnicalEvaluation
from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import classify_error_category, get_routed_chat_model, invoke_structured_llm
from app.prompts.evaluators import (
    TECHNICAL_EVALUATOR_SYSTEM_PROMPT,
    TECHNICAL_EVALUATOR_USER_PROMPT,
)

logger = get_logger(__name__)


class TechnicalEvaluator:
    """Agent that evaluates ONLY technical correctness, depth, and domain accuracy."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        if self._custom_llm is not None:
            return self._custom_llm
        return get_routed_chat_model(
            agent_name="TechnicalEvaluator",
            temperature=0.1,
            requires_structured_output=True,
        )

    def evaluate(
        self,
        candidate_answer: str,
        question: Dict[str, Any],
        job_role: str,
        experience_level: str,
        interview_type: str = "technical",
        active_follow_up_question: Optional[str] = None,
        previous_answers: Optional[List[str]] = None,
        recent_history: Optional[List[Dict[str, Any]]] = None,
    ) -> TechnicalEvaluation:
        """Run technical evaluation on candidate answer with optional follow-up/conversation context."""
        logger.info(f"Running Technical Evaluation on question index {question.get('question_index')}...")

        expected_elements = question.get("expected_answer_elements") or []
        expected_str = "\n".join(f"- {elem}" for elem in expected_elements) or "- Accurate domain explanation"

        criteria = question.get("evaluation_criteria") or []
        if isinstance(criteria, list):
            criteria_str = "\n".join(f"- {c}" for c in criteria)
        else:
            criteria_str = str(criteria)

        context_lines: List[str] = []
        if active_follow_up_question:
            context_lines.append(f"Turn Type: Follow-Up Answer")
            context_lines.append(f"Active Follow-Up Question: {active_follow_up_question}")
        else:
            context_lines.append("Turn Type: Initial Answer to Main Question")

        if previous_answers:
            context_lines.append("Earlier Candidate Answers on This Question:")
            for idx, prev in enumerate(previous_answers[-3:], start=1):
                context_lines.append(f"  {idx}. {prev.strip()[:500]}")

        bounded_history = (recent_history or [])[-6:]
        if bounded_history:
            context_lines.append("Recent Conversation Turns:")
            for turn in bounded_history:
                role = str(turn.get("role", "speaker")).capitalize()
                content = str(turn.get("content", "")).strip()
                if content:
                    tag = " (Follow-up)" if turn.get("is_follow_up") else ""
                    context_lines.append(f"  - [{role}{tag}]: {content[:300]}")

        evaluation_context_str = "\n".join(context_lines)

        system_content = TECHNICAL_EVALUATOR_SYSTEM_PROMPT.format(
            job_role=job_role,
            experience_level=experience_level,
            interview_type=interview_type,
            question_text=question.get("question_text", ""),
            skill=question.get("skill", "General"),
            difficulty=question.get("difficulty", "medium"),
            expected_answer_elements=expected_str,
            evaluation_criteria=criteria_str,
            evaluation_context=evaluation_context_str,
        )

        user_content = TECHNICAL_EVALUATOR_USER_PROMPT.format(
            candidate_answer=candidate_answer,
        )

        messages = [
            SystemMessage(content=system_content),
            HumanMessage(content=user_content),
        ]

        self.last_trace: Optional[Dict[str, Any]] = None
        try:
            llm = self._get_llm()
            result, trace_meta = invoke_structured_llm(
                llm,
                TechnicalEvaluation,
                messages,
                agent_name="TechnicalEvaluator",
            )
            self.last_trace = trace_meta
            logger.info(f"Technical evaluation score: {result.score:.1f}/10")
            return result
        except Exception as exc:
            err_cat = classify_error_category(exc)
            self.last_trace = {
                "agent": "TechnicalEvaluator",
                "status": err_cat,
                "attempts": 1,
                "latency_ms": 0.0,
                "prompt_tokens": None,
                "completion_tokens": None,
                "tokens_available": False,
                "error_category": err_cat,
                "error": str(exc)[:180],
            }
            logger.error(f"Technical evaluation failed ({err_cat}): {exc}", exc_info=True)
            # Safe conservative fallback
            return TechnicalEvaluation(
                score=5.0,
                strengths=["Candidate attempted an answer"],
                weaknesses=["Evaluation encountered an issue"],
                missing_concepts=[],
                technical_feedback="Technical answer recorded; detailed evaluation unavailable.",
            )
