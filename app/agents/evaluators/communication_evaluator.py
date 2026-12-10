from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.api.schemas.evaluation import CommunicationEvaluation
from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import classify_error_category, get_routed_chat_model, invoke_structured_llm
from app.prompts.evaluators import (
    COMMUNICATION_EVALUATOR_SYSTEM_PROMPT,
    COMMUNICATION_EVALUATOR_USER_PROMPT,
)

logger = get_logger(__name__)


class CommunicationEvaluator:
    """Agent that evaluates ONLY clarity, structure, and communication delivery."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        if self._custom_llm is not None:
            return self._custom_llm
        return get_routed_chat_model(
            agent_name="CommunicationEvaluator",
            temperature=0.1,
            requires_structured_output=True,
        )

    def evaluate(
        self,
        candidate_answer: str,
        question: Dict[str, Any],
        job_role: str,
        experience_level: str,
        language: str = "English",
        active_follow_up_question: Optional[str] = None,
        recent_history: Optional[List[Dict[str, Any]]] = None,
    ) -> CommunicationEvaluation:
        """Run communication evaluation on candidate answer with optional conversation context."""
        logger.info(f"Running Communication Evaluation on question index {question.get('question_index')}...")

        context_lines: List[str] = []
        if active_follow_up_question:
            context_lines.append("Turn Type: Focused Follow-Up Response")
            context_lines.append(f"Active Follow-Up Question: {active_follow_up_question}")
        else:
            context_lines.append("Turn Type: Initial Response to Main Question")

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

        system_content = COMMUNICATION_EVALUATOR_SYSTEM_PROMPT.format(
            job_role=job_role,
            experience_level=experience_level,
            language=language,
            question_text=question.get("question_text", ""),
            evaluation_context=evaluation_context_str,
        )

        user_content = COMMUNICATION_EVALUATOR_USER_PROMPT.format(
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
                CommunicationEvaluation,
                messages,
                agent_name="CommunicationEvaluator",
            )
            self.last_trace = trace_meta
            logger.info(f"Communication evaluation score: {result.score:.1f}/10")
            return result
        except Exception as exc:
            err_cat = classify_error_category(exc)
            self.last_trace = {
                "agent": "CommunicationEvaluator",
                "status": err_cat,
                "attempts": 1,
                "latency_ms": 0.0,
                "prompt_tokens": None,
                "completion_tokens": None,
                "tokens_available": False,
                "error_category": err_cat,
                "error": str(exc)[:180],
            }
            logger.error(f"Communication evaluation failed ({err_cat}): {exc}", exc_info=True)
            return CommunicationEvaluation(
                score=6.0,
                clarity_notes="Candidate communicated an answer",
                strengths=["Answer provided"],
                weaknesses=[],
                problem_solving_observations="Evaluation fallback used.",
            )
