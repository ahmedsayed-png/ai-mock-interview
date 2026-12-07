import re
from typing import Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from app.api.schemas.common import CandidateIntent
from app.api.schemas.evaluation import IntentClassificationResult
from app.core.config import settings
from app.core.logging import get_logger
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
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured for IntentClassifier.")
        return ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=0.0,
        )

    def classify_intent(
        self,
        candidate_message: str,
        current_question: str = "",
        language: str = "English",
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
        try:
            llm = self._get_llm()
            structured_llm = llm.with_structured_output(IntentClassificationResult)

            messages = [
                SystemMessage(
                    content=INTENT_SYSTEM_PROMPT.format(
                        current_question=current_question,
                        language=language,
                    )
                ),
                HumanMessage(
                    content=INTENT_USER_PROMPT.format(
                        candidate_message=cleaned,
                    )
                ),
            ]

            result = structured_llm.invoke(messages)
            if isinstance(result, IntentClassificationResult):
                logger.info(f"Classified intent via LLM: {result.intent.value} (conf={result.confidence:.2f})")
                return result
            if isinstance(result, dict):
                return IntentClassificationResult.model_validate(result)

            logger.warning(f"Unexpected return type from LLM intent classifier: {type(result)}. Defaulting to ANSWER.")
            return IntentClassificationResult(
                intent=CandidateIntent.ANSWER,
                confidence=0.7,
                reasoning="Default fallback to answer.",
            )
        except Exception as exc:
            logger.error(f"Error classifying intent with LLM: {exc}. Falling back to ANSWER.", exc_info=True)
            return IntentClassificationResult(
                intent=CandidateIntent.ANSWER,
                confidence=0.5,
                reasoning=f"Fallback due to classification error: {exc}",
            )
