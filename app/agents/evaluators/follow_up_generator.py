from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import classify_error_category, get_routed_chat_model, resilient_llm_invoke
from app.prompts.follow_up import (
    CLARIFICATION_SYSTEM_PROMPT,
    CLARIFICATION_USER_PROMPT,
    FOLLOW_UP_SYSTEM_PROMPT,
    FOLLOW_UP_USER_PROMPT,
    HINT_SYSTEM_PROMPT,
    HINT_USER_PROMPT,
)

logger = get_logger(__name__)


def _extract_response_text(res: Any) -> str:
    """Extract clean text from an LLM response (string or list of content blocks)."""
    content = res.content if hasattr(res, "content") else res
    if isinstance(content, str):
        text = content.strip()
    elif isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict):
                block_text = item.get("text")
                if isinstance(block_text, str) and block_text.strip():
                    parts.append(block_text.strip())
        text = "\n".join(parts).strip()
    elif content is None:
        text = ""
    else:
        text = str(content).strip()

    if not text:
        raise ValueError("LLM returned empty text content.")
    return text


class FollowUpGenerator:
    """Agent that generates targeted follow-up questions, contextual hints, and clarification requests."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        if self._custom_llm is not None:
            return self._custom_llm
        return get_routed_chat_model(
            agent_name="FollowUpGenerator",
            temperature=0.3,
        )

    def _invoke_text_llm(self, system_msg: str, user_msg: str, agent_name: str) -> str:
        """Invoke text LLM with resilience, token tracking, and trace recording."""
        self.last_trace: Optional[Dict[str, Any]] = None
        llm = self._get_llm()
        res, trace_meta = resilient_llm_invoke(
            llm.invoke,
            [SystemMessage(content=system_msg), HumanMessage(content=user_msg)],
            agent_name=agent_name,
        )
        self.last_trace = trace_meta
        return _extract_response_text(res)

    def generate_follow_up(
        self,
        question: Dict[str, Any],
        candidate_answer: str,
        target_concept: str,
        feedback_summary: str,
        job_role: str,
        experience_level: str,
        language: str = "English",
        excluded_questions: Optional[List[str]] = None,
    ) -> str:
        """Generate targeted, non-repeating follow-up question."""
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
        prior_pool = list(excluded_questions or [])
        if prior_pool:
            recent = "\n".join(f"- {q}" for q in prior_pool[-10:])
            user_msg = (
                f"{user_msg}\n\n"
                f"Do NOT repeat or paraphrase any of these previously asked questions:\n{recent}"
            )

        from app.services.question_history_service import QuestionHistoryService

        history_checker = QuestionHistoryService(None)
        try:
            for attempt in range(2):
                candidate_fu = self._invoke_text_llm(
                    system_msg, user_msg, "FollowUpGenerator.follow_up"
                )
                if not prior_pool:
                    return candidate_fu
                is_dup, _, sim = history_checker.check_duplicate(candidate_fu, prior_pool)
                if not is_dup:
                    return candidate_fu
                logger.warning(
                    f"Follow-up attempt {attempt + 1} duplicated prior question (sim={sim:.2f}). Retrying."
                )
                user_msg = (
                    f"{user_msg}\n\nPrevious follow-up ('{candidate_fu[:80]}') was too similar to "
                    f"an earlier question. Ask a fresh, distinct follow-up about {target_concept}."
                )
        except Exception as exc:
            err_cat = classify_error_category(exc)
            self.last_trace = {
                "agent": "FollowUpGenerator.follow_up",
                "status": err_cat,
                "attempts": 1,
                "latency_ms": 0.0,
                "prompt_tokens": None,
                "completion_tokens": None,
                "tokens_available": False,
                "error_category": err_cat,
                "error": str(exc)[:180],
            }
            logger.error(f"Failed to generate follow-up question via LLM ({err_cat}): {exc}", exc_info=True)

        fallback_options = [
            f"Could you elaborate specifically on how you would handle {target_concept} in this scenario?",
            f"What concrete failure modes or edge cases arise when implementing {target_concept} at scale?",
            f"How would you benchmark and validate your {target_concept} approach in production?",
        ]
        for fb in fallback_options:
            is_dup, _, _ = history_checker.check_duplicate(fb, prior_pool)
            if not is_dup:
                return fb
        return fallback_options[0]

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
            return self._invoke_text_llm(system_msg, user_msg, "FollowUpGenerator.hint")
        except Exception as exc:
            err_cat = classify_error_category(exc)
            self.last_trace = {
                "agent": "FollowUpGenerator.hint",
                "status": err_cat,
                "attempts": 1,
                "latency_ms": 0.0,
                "prompt_tokens": None,
                "completion_tokens": None,
                "tokens_available": False,
                "error_category": err_cat,
                "error": str(exc)[:180],
            }
            logger.error(f"Failed to generate hint via LLM ({err_cat}): {exc}", exc_info=True)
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
            return self._invoke_text_llm(system_msg, user_msg, "FollowUpGenerator.clarification")
        except Exception as exc:
            err_cat = classify_error_category(exc)
            self.last_trace = {
                "agent": "FollowUpGenerator.clarification",
                "status": err_cat,
                "attempts": 1,
                "latency_ms": 0.0,
                "prompt_tokens": None,
                "completion_tokens": None,
                "tokens_available": False,
                "error_category": err_cat,
                "error": str(exc)[:180],
            }
            logger.error(f"Failed to generate clarification via LLM ({err_cat}): {exc}", exc_info=True)
            return (
                f"I didn't quite catch that. Could you please clarify or expand your answer "
                f"regarding: \"{question.get('question_text', '')}\"?"
            )
