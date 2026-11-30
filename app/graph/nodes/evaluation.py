from typing import Any, Dict
from app.agents.evaluators.communication_evaluator import CommunicationEvaluator
from app.agents.evaluators.optimizer import ScoreOptimizer
from app.agents.evaluators.technical_evaluator import TechnicalEvaluator
from app.api.schemas.evaluation import (
    CommunicationEvaluation,
    MergedEvaluation,
    TechnicalEvaluation,
)
from app.core.logging import get_logger
from app.graph.state import InterviewState

logger = get_logger(__name__)


def evaluate_technical_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Execute technical depth and accuracy evaluation in parallel."""
    candidate_answer = state.get("candidate_answer") or ""
    current_question = state.get("current_question") or {}
    job_role = state.get("job_role", "Software Engineer")
    experience_level = state.get("experience_level", "mid")
    interview_type = state.get("interview_type", "technical")

    evaluator = TechnicalEvaluator()
    eval_result = evaluator.evaluate(
        candidate_answer=candidate_answer,
        question=current_question,
        job_role=job_role,
        experience_level=experience_level,
        interview_type=interview_type,
    )

    return {"technical_evaluation": eval_result.model_dump()}


def evaluate_communication_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Execute communication and structural evaluation in parallel."""
    candidate_answer = state.get("candidate_answer") or ""
    current_question = state.get("current_question") or {}
    job_role = state.get("job_role", "Software Engineer")
    experience_level = state.get("experience_level", "mid")
    language = state.get("language", "English")

    evaluator = CommunicationEvaluator()
    eval_result = evaluator.evaluate(
        candidate_answer=candidate_answer,
        question=current_question,
        job_role=job_role,
        experience_level=experience_level,
        language=language,
    )

    return {"communication_evaluation": eval_result.model_dump()}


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

    return {
        "average_score": avg_score,
        "evaluation_summary": {
            "technical_score": tech_score,
            "communication_score": comm_score,
            "average_score": avg_score,
            "strengths": tech_data.get("strengths", []) + comm_data.get("strengths", []),
            "weaknesses": tech_data.get("weaknesses", []) + comm_data.get("weaknesses", []),
        },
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
