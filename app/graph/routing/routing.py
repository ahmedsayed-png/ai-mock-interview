from typing import Literal
from app.api.schemas.common import CandidateIntent, OptimizerDecision
from app.core.logging import get_logger
from app.graph.state import InterviewState

logger = get_logger(__name__)


def route_by_intent(state: InterviewState) -> str:
    """Route execution based on classified candidate intent."""
    intent_val = (state.get("intent") or "ANSWER").upper()
    logger.debug(f"Routing by intent: {intent_val}")

    if intent_val == CandidateIntent.HINT.value:
        return "handle_hint"
    if intent_val == CandidateIntent.REPEAT.value:
        return "handle_repeat"
    if intent_val == CandidateIntent.UNCLEAR.value:
        return "handle_clarification"
    if intent_val == CandidateIntent.SKIP.value:
        return "handle_skip"
    if intent_val == CandidateIntent.END.value:
        return "handle_end"

    # Default to ANSWER branch
    return "dispatch_answer"


def route_by_optimizer_decision(state: InterviewState) -> str:
    """Route after ScoreOptimizer: follow-up or proceed to next question."""
    decision_val = state.get("optimizer_decision")
    logger.debug(f"Routing by optimizer decision: {decision_val}")

    if decision_val == OptimizerDecision.ASK_TARGETED_FOLLOW_UP.value:
        return "generate_follow_up"
    return "proceed_next_question"


def route_by_interview_completion(state: InterviewState) -> Literal["generate_final_report", "end"]:
    """Route after question progression: generate final report or return to candidate."""
    status = state.get("interview_status")
    if status == "completed":
        return "generate_final_report"
    return "end"
