from app.agents.evaluators.optimizer import ScoreOptimizer
from app.api.schemas.common import OptimizerDecision
from app.api.schemas.evaluation import (
    CommunicationEvaluation,
    MergedEvaluation,
    TechnicalEvaluation,
)


def create_merged_eval(tech_score: float, comm_score: float, missing=None, weaknesses=None) -> MergedEvaluation:
    avg = round((tech_score + comm_score) / 2.0, 2)
    return MergedEvaluation(
        technical_score=tech_score,
        communication_score=comm_score,
        average_score=avg,
        technical_evaluation=TechnicalEvaluation(
            score=tech_score,
            strengths=["Some strength"],
            weaknesses=weaknesses or [],
            missing_concepts=missing or [],
            technical_feedback="Sample feedback",
        ),
        communication_evaluation=CommunicationEvaluation(
            score=comm_score,
            clarity_notes="Clear",
            strengths=["Articulate"],
            weaknesses=[],
            problem_solving_observations="Good",
        ),
    )


def test_optimizer_low_score_triggers_follow_up():
    optimizer = ScoreOptimizer(score_threshold=6.0, max_follow_ups=2)
    merged = create_merged_eval(tech_score=4.0, comm_score=6.0, missing=["Deadlock avoidance algorithms"])

    result = optimizer.optimize(merged, current_follow_up_count=0, question={"question_text": "Concurrency in DB"})

    assert result.decision == OptimizerDecision.ASK_TARGETED_FOLLOW_UP
    assert result.follow_up_target == "Deadlock avoidance algorithms"
    assert result.average_score == 5.0


def test_optimizer_high_score_proceeds():
    optimizer = ScoreOptimizer(score_threshold=6.0, max_follow_ups=2)
    merged = create_merged_eval(tech_score=7.0, comm_score=8.0)

    result = optimizer.optimize(merged, current_follow_up_count=0, question={"question_text": "Sample Q"})

    assert result.decision == OptimizerDecision.PROCEED_NEXT_QUESTION
    assert result.average_score == 7.5


def test_optimizer_max_follow_ups_forces_proceed():
    optimizer = ScoreOptimizer(score_threshold=6.0, max_follow_ups=2)
    # Even with low score (2.0), if follow-up count reached limit (2), must proceed
    merged = create_merged_eval(tech_score=2.0, comm_score=2.0, missing=["Basic syntax"])

    result = optimizer.optimize(merged, current_follow_up_count=2, question={"question_text": "Sample Q"})

    assert result.decision == OptimizerDecision.PROCEED_NEXT_QUESTION
    assert "Moving forward" in result.feedback_summary
