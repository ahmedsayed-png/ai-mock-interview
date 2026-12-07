from typing import Any, Dict, List
from app.agents.evaluators.follow_up_generator import FollowUpGenerator
from app.agents.intent_classifier import IntentClassifier
from app.agents.report_generator import ReportGenerator
from app.api.schemas.common import CandidateIntent
from app.core.logging import get_logger
from app.graph.state import InterviewState

logger = get_logger(__name__)


def classify_intent_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Classify candidate input into canonical intent."""
    candidate_answer = state.get("candidate_answer") or ""
    current_q = state.get("current_question") or {}
    language = state.get("language", "English")

    classifier = IntentClassifier()
    result = classifier.classify_intent(
        candidate_message=candidate_answer,
        current_question=current_q.get("question_text", ""),
        language=language,
    )

    logger.info(f"Classified candidate message intent: {result.intent.value} ({result.reasoning})")

    # Record candidate's message in conversation history
    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "candidate",
            "content": candidate_answer,
            "intent": result.intent.value,
            "question_index": state.get("current_question_index", 0),
        }
    )

    return {
        "intent": result.intent.value,
        "conversation_history": conv_history,
    }


def generate_follow_up_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Generate targeted follow-up question when candidate scored below threshold."""
    current_q = state.get("current_question") or {}
    candidate_answer = state.get("candidate_answer") or ""
    target_concept = state.get("follow_up_target") or "technical trade-offs"
    tech_data = state.get("technical_evaluation") or {}
    feedback_summary = tech_data.get("technical_feedback") or "Please elaborate on this aspect."
    job_role = state.get("job_role", "Software Engineer")
    experience_level = state.get("experience_level", "mid")
    language = state.get("language", "English")
    follow_up_count = state.get("follow_up_count", 0) + 1

    generator = FollowUpGenerator()
    follow_up_question = generator.generate_follow_up(
        question=current_q,
        candidate_answer=candidate_answer,
        target_concept=target_concept,
        feedback_summary=feedback_summary,
        job_role=job_role,
        experience_level=experience_level,
        language=language,
    )

    logger.info(f"Generated follow-up question #{follow_up_count}: '{follow_up_question[:60]}...'")

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": follow_up_question,
            "is_follow_up": True,
            "follow_up_count": follow_up_count,
            "question_index": state.get("current_question_index", 0),
        }
    )

    return {
        "follow_up_count": follow_up_count,
        "response_message": follow_up_question,
        "conversation_history": conv_history,
    }


def proceed_next_question_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Archive answered question and transition to next planned question or completion."""
    current_idx = state.get("current_question_index", 0)
    current_q = state.get("current_question") or {}
    plan = state.get("interview_plan") or {}
    questions = plan.get("questions", [])
    total_q = len(questions) if questions else state.get("number_of_questions", 0)

    # 1. Archive current question result
    tech_data = state.get("technical_evaluation") or {}
    comm_data = state.get("communication_evaluation") or {}

    q_result = {
        "question_id": current_q.get("question_id"),
        "question_index": current_idx,
        "question_text": current_q.get("question_text", ""),
        "skill": current_q.get("skill", ""),
        "difficulty": current_q.get("difficulty", "medium"),
        "candidate_answer": state.get("candidate_answer", ""),
        "technical_score": tech_data.get("score"),
        "communication_score": comm_data.get("score"),
        "average_score": state.get("average_score"),
        "strengths": tech_data.get("strengths", []) + comm_data.get("strengths", []),
        "weaknesses": tech_data.get("weaknesses", []) + comm_data.get("weaknesses", []),
        "follow_up_count": state.get("follow_up_count", 0),
        "status": "answered",
    }

    question_results = list(state.get("question_results") or [])
    # Replace if same question index already exists (from follow-ups), otherwise append
    existing_idx = next((i for i, r in enumerate(question_results) if r.get("question_index") == current_idx), None)
    if existing_idx is not None:
        question_results[existing_idx] = q_result
    else:
        question_results.append(q_result)

    completed_questions = list(state.get("completed_questions") or [])
    if current_idx not in completed_questions:
        completed_questions.append(current_idx)

    next_idx = current_idx + 1

    # 2. Check if more questions remain
    if next_idx < total_q and next_idx < len(questions):
        next_q = questions[next_idx]
        transition_msg = (
            f"Thank you. Let's move to question {next_idx + 1} of {total_q}:\n\n"
            f"{next_q.get('question_text')}"
        )

        conv_history = list(state.get("conversation_history") or [])
        conv_history.append(
            {
                "role": "interviewer",
                "content": transition_msg,
                "question_index": next_idx,
                "question_id": next_q.get("question_id"),
            }
        )

        logger.info(f"Advanced to next question {next_idx + 1}/{total_q}")

        return {
            "current_question_index": next_idx,
            "current_question": next_q,
            "follow_up_count": 0,
            "follow_up_target": None,
            "question_results": question_results,
            "completed_questions": completed_questions,
            "response_message": transition_msg,
            "conversation_history": conv_history,
            "interview_status": "in_progress",
        }

    # All questions finished
    logger.info(f"Completed all {total_q} questions. Transitioning to completion.")
    closing_msg = "Thank you! You have answered all interview questions. Generating your evaluation report..."
    return {
        "question_results": question_results,
        "completed_questions": completed_questions,
        "interview_status": "completed",
        "response_message": closing_msg,
    }


def handle_hint_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Deliver encouraging hint while keeping current question active."""
    current_q = state.get("current_question") or {}
    candidate_msg = state.get("candidate_answer") or ""
    language = state.get("language", "English")

    generator = FollowUpGenerator()
    hint_text = generator.generate_hint(
        question=current_q,
        candidate_message=candidate_msg,
        language=language,
    )

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": f"[Hint]: {hint_text}",
            "question_index": state.get("current_question_index", 0),
        }
    )

    return {
        "response_message": hint_text,
        "conversation_history": conv_history,
    }


def handle_repeat_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Repeat the current active question without advancing or penalizing."""
    current_q = state.get("current_question") or {}
    current_idx = state.get("current_question_index", 0)
    total_q = state.get("number_of_questions", 0)
    question_text = current_q.get("question_text", "No active question available.")
    repeat_msg = f"Sure, here is question {current_idx + 1} of {total_q} again:\n\n{question_text}"

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": repeat_msg,
            "question_index": current_idx,
            "question_id": current_q.get("question_id"),
        }
    )

    return {
        "response_message": repeat_msg,
        "conversation_history": conv_history,
    }


def handle_clarification_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Request clarification without advancing the question."""
    current_q = state.get("current_question") or {}
    candidate_msg = state.get("candidate_answer") or ""
    language = state.get("language", "English")

    generator = FollowUpGenerator()
    clarification_text = generator.generate_clarification(
        question=current_q,
        candidate_message=candidate_msg,
        language=language,
    )

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": clarification_text,
            "question_index": state.get("current_question_index", 0),
        }
    )

    return {
        "response_message": clarification_text,
        "conversation_history": conv_history,
    }


def handle_skip_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Mark current question as skipped and advance to next."""
    current_idx = state.get("current_question_index", 0)
    current_q = state.get("current_question") or {}
    plan = state.get("interview_plan") or {}
    questions = plan.get("questions", [])
    total_q = len(questions) if questions else state.get("number_of_questions", 0)

    # 1. Record skip
    skipped_questions = list(state.get("skipped_questions") or [])
    if current_idx not in skipped_questions:
        skipped_questions.append(current_idx)

    skip_result = {
        "question_id": current_q.get("question_id"),
        "question_index": current_idx,
        "question_text": current_q.get("question_text", ""),
        "skill": current_q.get("skill", ""),
        "difficulty": current_q.get("difficulty", "medium"),
        "candidate_answer": "[SKIPPED]",
        "technical_score": 0.0,
        "communication_score": 0.0,
        "average_score": 0.0,
        "strengths": [],
        "weaknesses": ["Candidate chose to skip this question"],
        "follow_up_count": 0,
        "status": "skipped",
    }

    question_results = list(state.get("question_results") or [])
    existing_idx = next((i for i, r in enumerate(question_results) if r.get("question_index") == current_idx), None)
    if existing_idx is not None:
        question_results[existing_idx] = skip_result
    else:
        question_results.append(skip_result)

    next_idx = current_idx + 1

    # 2. Advance to next question or end
    if next_idx < total_q and next_idx < len(questions):
        next_q = questions[next_idx]
        skip_msg = (
            f"Understood, skipping this question. Let's move to question {next_idx + 1} of {total_q}:\n\n"
            f"{next_q.get('question_text')}"
        )
        conv_history = list(state.get("conversation_history") or [])
        conv_history.append(
            {
                "role": "interviewer",
                "content": skip_msg,
                "question_index": next_idx,
                "question_id": next_q.get("question_id"),
            }
        )

        return {
            "current_question_index": next_idx,
            "current_question": next_q,
            "follow_up_count": 0,
            "follow_up_target": None,
            "skipped_questions": skipped_questions,
            "question_results": question_results,
            "response_message": skip_msg,
            "conversation_history": conv_history,
            "interview_status": "in_progress",
        }

    # All questions finished
    closing_msg = "Question skipped. You have reached the end of the interview! Generating your evaluation report..."
    return {
        "skipped_questions": skipped_questions,
        "question_results": question_results,
        "interview_status": "completed",
        "response_message": closing_msg,
    }


def handle_end_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Gracefully handle candidate requested early termination."""
    logger.info("Candidate requested early termination of the interview.")
    return {
        "interview_status": "completed",
        "response_message": "Interview terminated upon candidate request. Preparing your final evaluation report...",
    }


def generate_final_report_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Synthesize comprehensive final report from ground-truth recorded data."""
    generator = ReportGenerator()
    report = generator.generate_report(
        candidate_name=state.get("candidate_name", "Candidate"),
        job_role=state.get("job_role", "Software Engineer"),
        experience_level=state.get("experience_level", "mid"),
        interview_type=state.get("interview_type", "mixed"),
        total_questions=state.get("number_of_questions", 0),
        question_results=state.get("question_results", []),
        skipped_questions=state.get("skipped_questions", []),
    )

    summary_msg = (
        f"Thank you for completing the interview!\n\n"
        f"### Performance Summary\n"
        f"- **Overall Score**: {report.overall_score}/10.0\n"
        f"- **Technical Score**: {report.technical_score}/10.0\n"
        f"- **Communication Score**: {report.communication_score}/10.0\n\n"
        f"**Summary**: {report.summary}\n\n"
        f"Your detailed report and personalized learning plan have been saved."
    )

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": summary_msg,
            "final_report": True,
        }
    )

    return {
        "interview_status": "completed",
        "final_report": report.model_dump(),
        "response_message": summary_msg,
        "conversation_history": conv_history,
    }
