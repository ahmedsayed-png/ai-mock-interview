from typing import Any, Dict, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core.config import settings
from app.core.logging import get_logger
from app.prompts.follow_up import (
    CLARIFICATION_SYSTEM_PROMPT,
    CLARIFICATION_USER_PROMPT,
    FOLLOW_UP_SYSTEM_PROMPT,
    FOLLOW_UP_USER_PROMPT,
    HINT_SYSTEM_PROMPT,
    HINT_USER_PROMPT,
)

logger = get_logger(__name__)


class FollowUpGenerator:
    """Agent that generates targeted follow-up questions, contextual hints, and clarification requests."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        if self._custom_llm is not None:
            return self._custom_llm
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured for FollowUpGenerator.")
        return ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=0.3,
        )

    def generate_follow_up(
        self,
        question: Dict[str, Any],
        candidate_answer: str,
        target_concept: str,
        feedback_summary: str,
        job_role: str,
        experience_level: str,
        language: str = "English",
    ) -> str:
        """Generate targeted follow-up question."""
        logger.info(f"Generating follow-up question targeting '{target_concept}'...")

        system_msg = FOLLOW_UP_SYSTEM_PROMPT.format(
            job_role=job_role,
            experience_level=experience_level,
            language=language,
            question_text=question.get("question_text", ""),
            target_concept=target_concept,
            feedback_summary=feedback_summary,
        )
        user_msg = FOLLOW_UP_USER_PROMPT.format(candidate_answer=candidate_answer)

        try:
            llm = self._get_llm()
            res = llm.invoke([SystemMessage(content=system_msg), HumanMessage(content=user_msg)])
            return res.content.strip() if hasattr(res, "content") else str(res).strip()
        except Exception as exc:
            logger.error(f"Failed to generate follow-up question via LLM: {exc}", exc_info=True)
            return (
                f"Could you elaborate specifically on how you would handle {target_concept} "
                f"in this scenario?"
            )

    def generate_hint(
        self,
        question: Dict[str, Any],
        candidate_message: str,
        language: str = "English",
    ) -> str:
        """Generate contextual hint without revealing the complete solution."""
        logger.info(f"Generating hint for question index {question.get('question_index')}...")

        expected = question.get("expected_answer_elements") or []
        expected_str = ", ".join(expected[:2]) if expected else "core principles"

        system_msg = HINT_SYSTEM_PROMPT.format(
            question_text=question.get("question_text", ""),
            skill=question.get("skill", "the domain"),
            expected_elements=expected_str,
            language=language,
        )
        user_msg = HINT_USER_PROMPT.format(candidate_message=candidate_message)

        try:
            llm = self._get_llm()
            res = llm.invoke([SystemMessage(content=system_msg), HumanMessage(content=user_msg)])
            return res.content.strip() if hasattr(res, "content") else str(res).strip()
        except Exception as exc:
            logger.error(f"Failed to generate hint via LLM: {exc}", exc_info=True)
            return (
                f"Think about the core architectural trade-offs involved in {question.get('skill', 'this problem')}. "
                f"How would you approach it step-by-step?"
            )

    def generate_clarification(
        self,
        question: Dict[str, Any],
        candidate_message: str,
        language: str = "English",
    ) -> str:
        """Generate clarification request when candidate utterance is unclear."""
        logger.info(f"Generating clarification prompt for question index {question.get('question_index')}...")

        system_msg = CLARIFICATION_SYSTEM_PROMPT.format(
            question_text=question.get("question_text", ""),
            language=language,
        )
        user_msg = CLARIFICATION_USER_PROMPT.format(candidate_message=candidate_message)

        try:
            llm = self._get_llm()
            res = llm.invoke([SystemMessage(content=system_msg), HumanMessage(content=user_msg)])
            return res.content.strip() if hasattr(res, "content") else str(res).strip()
        except Exception as exc:
            logger.error(f"Failed to generate clarification via LLM: {exc}", exc_info=True)
            return (
                f"I didn't quite catch that. Could you please clarify or expand your answer "
                f"regarding: \"{question.get('question_text', '')}\"?"
            )
