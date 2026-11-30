from typing import Any, Dict, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from app.api.schemas.evaluation import CommunicationEvaluation
from app.core.config import settings
from app.core.logging import get_logger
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
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured for CommunicationEvaluator.")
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
        language: str = "English",
    ) -> CommunicationEvaluation:
        """Run communication evaluation on candidate answer."""
        logger.info(f"Running Communication Evaluation on question index {question.get('question_index')}...")

        system_content = COMMUNICATION_EVALUATOR_SYSTEM_PROMPT.format(
            job_role=job_role,
            experience_level=experience_level,
            language=language,
            question_text=question.get("question_text", ""),
        )

        user_content = COMMUNICATION_EVALUATOR_USER_PROMPT.format(
            candidate_answer=candidate_answer,
        )

        messages = [
            SystemMessage(content=system_content),
            HumanMessage(content=user_content),
        ]

        llm = self._get_llm()
        structured_llm = llm.with_structured_output(CommunicationEvaluation)

        try:
            result = structured_llm.invoke(messages)
            if isinstance(result, CommunicationEvaluation):
                logger.info(f"Communication evaluation score: {result.score:.1f}/10")
                return result
            if isinstance(result, dict):
                return CommunicationEvaluation.model_validate(result)

            raise ValueError(f"Unexpected communication evaluator result: {type(result)}")
        except Exception as exc:
            logger.error(f"Communication evaluation failed: {exc}", exc_info=True)
            return CommunicationEvaluation(
                score=6.0,
                clarity_notes="Candidate communicated an answer",
                strengths=["Answer provided"],
                weaknesses=[],
                problem_solving_observations="Evaluation fallback used.",
            )
