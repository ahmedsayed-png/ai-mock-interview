from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from app.api.schemas.evaluation import TechnicalEvaluation
from app.core.config import settings
from app.core.logging import get_logger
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
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured for TechnicalEvaluator.")
        return ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=0.1,
        )

    def evaluate(
        self,
        candidate_answer: str,
        question: Dict[str, Any],
        job_role: str,
        experience_level: str,
        interview_type: str = "technical",
    ) -> TechnicalEvaluation:
        """Run technical evaluation on candidate answer."""
        logger.info(f"Running Technical Evaluation on question index {question.get('question_index')}...")

        expected_elements = question.get("expected_answer_elements") or []
        expected_str = "\n".join(f"- {elem}" for elem in expected_elements) or "- Accurate domain explanation"

        criteria = question.get("evaluation_criteria") or []
        if isinstance(criteria, list):
            criteria_str = "\n".join(f"- {c}" for c in criteria)
        else:
            criteria_str = str(criteria)

        system_content = TECHNICAL_EVALUATOR_SYSTEM_PROMPT.format(
            job_role=job_role,
            experience_level=experience_level,
            interview_type=interview_type,
            question_text=question.get("question_text", ""),
            skill=question.get("skill", "General"),
            difficulty=question.get("difficulty", "medium"),
            expected_answer_elements=expected_str,
            evaluation_criteria=criteria_str,
        )

        user_content = TECHNICAL_EVALUATOR_USER_PROMPT.format(
            candidate_answer=candidate_answer,
        )

        messages = [
            SystemMessage(content=system_content),
            HumanMessage(content=user_content),
        ]

        llm = self._get_llm()
        structured_llm = llm.with_structured_output(TechnicalEvaluation)

        try:
            result = structured_llm.invoke(messages)
            if isinstance(result, TechnicalEvaluation):
                logger.info(f"Technical evaluation score: {result.score:.1f}/10")
                return result
            if isinstance(result, dict):
                return TechnicalEvaluation.model_validate(result)

            raise ValueError(f"Unexpected technical evaluator result: {type(result)}")
        except Exception as exc:
            logger.error(f"Technical evaluation failed: {exc}", exc_info=True)
            # Safe conservative fallback
            return TechnicalEvaluation(
                score=5.0,
                strengths=["Candidate attempted an answer"],
                weaknesses=["Evaluation encountered an issue"],
                missing_concepts=[],
                technical_feedback="Technical answer recorded; detailed evaluation unavailable.",
            )
