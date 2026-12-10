import re
from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.api.schemas.common import CandidateIntent
from app.api.schemas.evaluation import IntentClassificationResult
from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import classify_error_category, get_routed_chat_model, invoke_structured_llm
from app.core.security import PromptInjectionGuard
from app.prompts.intent import INTENT_SYSTEM_PROMPT, INTENT_USER_PROMPT

logger = get_logger(__name__)


# Deterministic command patterns for instant, unambiguous recognition
_FAST_COMMAND_PATTERNS = {
    CandidateIntent.SKIP: re.compile(
        r"^(skip|pass|next\s+question|let'?s\s+move\s+on|i\s+don'?t\s+know|skip\s+this|skip\s+please|please\s+skip)[\s?!.]*$",
        re.IGNORECASE,
    ),
    CandidateIntent.HINT: re.compile(
        r"^(hint|hints|clue|give\s+me\s+a\s+hint|can\s+i\s+get\s+a\s+hint(\s+please)?|hint\s+please|please\s+give\s+me\s+a\s+hint|any\s+hints|i\s+need\s+a\s+hint)[\s?!.]*$",
        re.IGNORECASE,
    ),
    CandidateIntent.REPEAT: re.compile(
        r"^(repeat|repeat\s+(the\s+)?question|say\s+that\s+again|come\s+again|pardon|what\s+was\s+the\s+question)[\s?!.]*$",
        re.IGNORECASE,
    ),
    CandidateIntent.END: re.compile(
        r"^(end|exit|quit|stop|end\s+interview|finish\s+interview|stop\s+interview|terminate)[\s?!.]*$",
        re.IGNORECASE,
    ),
}


class IntentClassifier:
    """Agent that classifies candidate utterances into canonical intents."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        if self._custom_llm is not None:
            return self._custom_llm
        return get_routed_chat_model(
            agent_name="IntentClassifier",
            temperature=0.0,
            requires_structured_output=True,
        )

    def classify_intent(
        self,
        candidate_message: str,
        current_question: str = "",
        language: str = "English",
        recent_history: Optional[List[Dict[str, Any]]] = None,
    ) -> IntentClassificationResult:
        cleaned = PromptInjectionGuard.sanitize(candidate_message)

        # Check empty or whitespace
        if not cleaned:
            return IntentClassificationResult(
                intent=CandidateIntent.UNCLEAR,
                confidence=1.0,
                reasoning="Candidate provided an empty message.",
            )

        is_suspicious, reason = PromptInjectionGuard.inspect(cleaned)
        if is_suspicious and settings.PROMPT_INJECTION_BLOCK:
            logger.warning(f"Prompt injection detected in candidate message: {reason}")
            return IntentClassificationResult(
                intent=CandidateIntent.UNCLEAR,
                confidence=1.0,
                reasoning="Message flagged by prompt injection guard; requesting clarification.",
            )

        # 1. Fast deterministic check for unambiguous commands
        for intent, pattern in _FAST_COMMAND_PATTERNS.items():
            if pattern.match(cleaned):
                logger.info(f"Classified intent via deterministic fast-path: {intent.value}")
                return IntentClassificationResult(
                    intent=intent,
                    confidence=1.0,
                    reasoning=f"Matched explicit command pattern for {intent.value}.",
                )

        # 2. Contextual classification via Gemini structured output
        self.last_trace: Optional[Dict[str, Any]] = None
        try:
            llm = self._get_llm()

            bounded_history = (recent_history or [])[-6:]
            if bounded_history:
                history_lines = []
                for turn in bounded_history:
                    role = str(turn.get("role", "speaker")).capitalize()
                    content = str(turn.get("content", "")).strip()
                    if content:
                        tag = " (Follow-up)" if turn.get("is_follow_up") else ""
                        history_lines.append(f"- [{role}{tag}]: {content[:300]}")
                recent_conv_str = "\n".join(history_lines) or "No prior turns."
            else:
                recent_conv_str = "No prior turns."

            messages = [
                SystemMessage(
                    content=INTENT_SYSTEM_PROMPT.format(
                        current_question=current_question,
                        language=language,
                        recent_conversation=recent_conv_str,
                    )
                ),
                HumanMessage(
                    content=INTENT_USER_PROMPT.format(
                        candidate_message=cleaned,
                    )
                ),
            ]

            result, trace_meta = invoke_structured_llm(
                llm,
                IntentClassificationResult,
                messages,
                agent_name="IntentClassifier",
            )
            self.last_trace = trace_meta
            logger.info(f"Classified intent via LLM: {result.intent.value} (conf={result.confidence:.2f})")
            return result
        except Exception as exc:
            err_cat = classify_error_category(exc)
            self.last_trace = {
                "agent": "IntentClassifier",
                "status": err_cat,
                "attempts": 1,
                "latency_ms": 0.0,
                "prompt_tokens": None,
                "completion_tokens": None,
                "tokens_available": False,
                "error_category": err_cat,
                "error": str(exc)[:180],
            }
            logger.error(f"Error classifying intent with LLM ({err_cat}): {exc}. Falling back to ANSWER.", exc_info=True)
            return IntentClassificationResult(
                intent=CandidateIntent.ANSWER,
                confidence=0.5,
                reasoning=f"Fallback due to classification error ({err_cat}): {exc}",
            )
