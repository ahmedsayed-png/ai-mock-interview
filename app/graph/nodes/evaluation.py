from typing import Any, Dict, List, Optional
from app.agents.evaluators.communication_evaluator import CommunicationEvaluator
from app.agents.evaluators.optimizer import ScoreOptimizer
from app.agents.evaluators.technical_evaluator import TechnicalEvaluator
from app.api.schemas.evaluation import (
    CommunicationEvaluation,
    MergedEvaluation,
    TechnicalEvaluation,
)
from app.core.logging import get_logger
from app.core.observability import build_trace_event
from app.graph.state import InterviewState

logger = get_logger(__name__)


def build_evaluation_context(state: InterviewState, max_turns: int = 6) -> Dict[str, Any]:
    """Extract bounded recent conversation context and active follow-up details for evaluators."""
    current_idx = state.get("current_question_index", 0)
    candidate_answer = (state.get("candidate_answer") or "").strip()
    raw_history = list(state.get("conversation_history") or [])

    # Exclude the trailing candidate turn just appended by classify_intent_node
    if (
        raw_history
        and raw_history[-1].get("role") == "candidate"
        and str(raw_history[-1].get("content", "")).strip() == candidate_answer
    ):
        prior_history = raw_history[:-1]
    else:
        prior_history = raw_history

    question_turns = [
        t for t in prior_history
        if t.get("question_index") is None or t.get("question_index") == current_idx
    ]
    recent_history = question_turns[-max_turns:]

    active_follow_up_question: Optional[str] = None
    if state.get("follow_up_count", 0) > 0 or any(t.get("is_follow_up") for t in question_turns):
        for turn in reversed(question_turns):
            if turn.get("role") == "interviewer" and turn.get("is_follow_up"):
                active_follow_up_question = str(turn.get("content", "")).strip() or None
                break

    previous_answers: List[str] = [
        str(turn.get("content", "")).strip()
        for turn in question_turns
        if turn.get("role") == "candidate"
        and turn.get("intent") in (None, "ANSWER")
        and str(turn.get("content", "")).strip()
    ]

    return {
        "active_follow_up_question": active_follow_up_question,
        "previous_answers": previous_answers,
        "recent_history": recent_history,
    }


def evaluate_technical_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Execute technical depth and accuracy evaluation in parallel."""
    candidate_answer = state.get("candidate_answer") or ""
    current_question = state.get("current_question") or {}
    job_role = state.get("job_role", "Software Engineer")
    experience_level = state.get("experience_level", "mid")
    interview_type = state.get("interview_type", "technical")
    ctx = build_evaluation_context(state)

    evaluator = TechnicalEvaluator()
    eval_result = evaluator.evaluate(
        candidate_answer=candidate_answer,
        question=current_question,
        job_role=job_role,
        experience_level=experience_level,
        interview_type=interview_type,
        active_follow_up_question=ctx["active_follow_up_question"],
        previous_answers=ctx["previous_answers"],
        recent_history=ctx["recent_history"],
    )

    tech_dict = eval_result.model_dump()
    if isinstance(getattr(evaluator, "last_trace", None), dict):
        tech_dict["_trace"] = evaluator.last_trace
    return {"technical_evaluation": tech_dict}


def evaluate_communication_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Execute communication and structural evaluation in parallel."""
    candidate_answer = state.get("candidate_answer") or ""
    current_question = state.get("current_question") or {}
    job_role = state.get("job_role", "Software Engineer")
    experience_level = state.get("experience_level", "mid")
    language = state.get("language", "English")
    ctx = build_evaluation_context(state)

    evaluator = CommunicationEvaluator()
    eval_result = evaluator.evaluate(
        candidate_answer=candidate_answer,
        question=current_question,
        job_role=job_role,
        experience_level=experience_level,
        language=language,
        active_follow_up_question=ctx["active_follow_up_question"],
        recent_history=ctx["recent_history"],
    )

    comm_dict = eval_result.model_dump()
    if isinstance(getattr(evaluator, "last_trace", None), dict):
        comm_dict["_trace"] = evaluator.last_trace
    return {"communication_evaluation": comm_dict}


def merge_evaluations_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Fan-in point merging parallel technical and communication evaluations."""
    tech_data = state.get("technical_evaluation") or {}
    comm_data = state.get("communication_evaluation") or {}

    tech_score = float(tech_data.get("score", 5.0))
    comm_score = float(comm_data.get("score", 5.0))
    avg_score = round((tech_score + comm_score) / 2.0, 2)

    logger.info(
        f"Merged parallel evaluations: tech={tech_score:.1f}, "
        f"comm={comm_score:.1f} -> avg={avg_score:.1f}"
    )

    trace = list(state.get("execution_trace") or [])
    for node_name, t_meta in (
        ("evaluate_technical", tech_data.get("_trace")),
        ("evaluate_communication", comm_data.get("_trace")),
    ):
        if isinstance(t_meta, dict):
            trace.append(
                build_trace_event(
                    event_type="llm_evaluation",
                    node_or_agent=node_name,
                    status=t_meta.get("status", "success"),
                    duration_ms=float(t_meta.get("latency_ms", 0.0)),
                    attempts=int(t_meta.get("attempts", 1)),
                    prompt_tokens=t_meta.get("prompt_tokens"),
                    completion_tokens=t_meta.get("completion_tokens"),
                    tokens_available=t_meta.get("tokens_available"),
                    error_category=t_meta.get("error_category"),
                    error=t_meta.get("error"),
                )
            )

    return {
        "average_score": avg_score,
        "evaluation_summary": {
            "technical_score": tech_score,
            "communication_score": comm_score,
            "average_score": avg_score,
            "strengths": tech_data.get("strengths", []) + comm_data.get("strengths", []),
            "weaknesses": tech_data.get("weaknesses", []) + comm_data.get("weaknesses", []),
        },
        "execution_trace": trace[-30:],
    }


def score_optimizer_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Score & Loop Optimizer deciding follow-up vs next question."""
    tech_data = state.get("technical_evaluation") or {}
    comm_data = state.get("communication_evaluation") or {}
    avg_score = state.get("average_score", 5.0)
    current_follow_ups = state.get("follow_up_count", 0)
    current_question = state.get("current_question") or {}

    tech_eval = TechnicalEvaluation(
        score=float(tech_data.get("score", 5.0)),
        strengths=tech_data.get("strengths") or [],
        weaknesses=tech_data.get("weaknesses") or [],
        missing_concepts=tech_data.get("missing_concepts") or [],
        technical_feedback=tech_data.get("technical_feedback") or "",
    )
    comm_eval = CommunicationEvaluation(
        score=float(comm_data.get("score", 5.0)),
        clarity_notes=comm_data.get("clarity_notes") or "",
        strengths=comm_data.get("strengths") or [],
        weaknesses=comm_data.get("weaknesses") or [],
        problem_solving_observations=comm_data.get("problem_solving_observations") or "",
    )

    merged = MergedEvaluation(
        technical_score=tech_eval.score,
        communication_score=comm_eval.score,
        average_score=avg_score,
        technical_evaluation=tech_eval,
        communication_evaluation=comm_eval,
    )

    optimizer = ScoreOptimizer()
    opt_result = optimizer.optimize(
        merged=merged,
        current_follow_up_count=current_follow_ups,
        question=current_question,
    )

    logger.info(f"ScoreOptimizer decision: {opt_result.decision.value}")

    return {
        "optimizer_decision": opt_result.decision.value,
        "follow_up_target": opt_result.follow_up_target,
    }
