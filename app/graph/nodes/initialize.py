from typing import Any, Dict
from app.core.logging import get_logger
from app.graph.state import InterviewState

logger = get_logger(__name__)


def initialize_session_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Initialize session state defaults and validation."""
    logger.info(f"Initializing graph state for session: {state.get('session_id')}")

    return {
        "current_question_index": state.get("current_question_index", 0),
        "follow_up_count": state.get("follow_up_count", 0),
        "conversation_history": state.get("conversation_history") or [],
        "question_results": state.get("question_results") or [],
        "skipped_questions": state.get("skipped_questions") or [],
        "interview_status": "in_progress",
    }


def load_interview_plan_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Verify and load the structured interview plan into active state."""
    plan = state.get("interview_plan")
    if not plan:
        logger.error(f"Cannot load interview plan: missing plan for session {state.get('session_id')}")
        return {"interview_status": "failed"}

    questions = plan.get("questions", [])
    logger.info(
        f"Loaded plan with {len(questions)} questions for candidate "
        f"'{state.get('candidate_name')}' ({state.get('job_role')})"
    )

    return {
        "number_of_questions": len(questions) if questions else state.get("number_of_questions", 0),
        "interview_status": "in_progress",
    }


def select_first_question_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Select the initial question and format starting conversation message."""
    plan = state.get("interview_plan") or {}
    questions = plan.get("questions", [])

    if not questions:
        logger.warning("No questions found in interview plan during first question selection.")
        return {
            "current_question": None,
            "interview_status": "failed",
        }

    first_question = questions[0]
    conversation_history = list(state.get("conversation_history") or [])

    interviewer_opening = (
        f"Hello {state.get('candidate_name', 'there')}. Welcome to your {state.get('experience_level', '')} "
        f"{state.get('job_role', '')} mock interview. Let's begin with our first question:\n\n"
        f"{first_question.get('question_text')}"
    )

    conversation_history.append(
        {
            "role": "interviewer",
            "content": interviewer_opening,
            "question_index": 0,
            "question_id": first_question.get("question_id"),
        }
    )

    logger.info(f"Selected question 0: '{first_question.get('question_text')[:60]}...'")

    return {
        "current_question_index": 0,
        "current_question": first_question,
        "conversation_history": conversation_history,
        "interview_status": "in_progress",
    }
