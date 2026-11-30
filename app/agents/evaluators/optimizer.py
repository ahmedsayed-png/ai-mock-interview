from typing import Any, Dict, Optional
from app.api.schemas.common import OptimizerDecision
from app.api.schemas.evaluation import (
    CommunicationEvaluation,
    MergedEvaluation,
    OptimizerResult,
    TechnicalEvaluation,
)
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class ScoreOptimizer:
    """Evaluates combined scores against rules to decide next conversational step."""

    def __init__(
        self,
        score_threshold: Optional[float] = None,
        max_follow_ups: Optional[int] = None,
    ):
        self.score_threshold = (
            score_threshold
            if score_threshold is not None
            else settings.FOLLOW_UP_SCORE_THRESHOLD
        )
        self.max_follow_ups = (
            max_follow_ups
            if max_follow_ups is not None
            else settings.MAX_FOLLOW_UPS_PER_QUESTION
        )

    def optimize(
        self,
        merged: MergedEvaluation,
        current_follow_up_count: int,
        question: Dict[str, Any],
    ) -> OptimizerResult:
        tech_eval = merged.technical_evaluation
        comm_eval = merged.communication_evaluation
        avg_score = merged.average_score

        logger.info(
            f"Optimizing score: tech={merged.technical_score:.1f}, "
            f"comm={merged.communication_score:.1f}, avg={avg_score:.1f}, "
            f"follow_ups={current_follow_up_count}/{self.max_follow_ups}"
        )

        # Rule 1: If maximum follow-ups reached for this main question, proceed regardless of score
        if current_follow_up_count >= self.max_follow_ups:
            logger.info("Maximum follow-up question limit reached. Proceeding to next question.")
            return OptimizerResult(
                technical_score=merged.technical_score,
                communication_score=merged.communication_score,
                average_score=avg_score,
                decision=OptimizerDecision.PROCEED_NEXT_QUESTION,
                follow_up_recommendation=None,
                feedback_summary=f"Completed {current_follow_up_count} follow-up(s). Moving forward.",
                follow_up_target=None,
            )

        # Rule 2: If average score is below threshold, identify targeted follow-up focus
        if avg_score < self.score_threshold:
            # Determine target concept from missing concepts or technical weaknesses
            target_concept = None
            if tech_eval.missing_concepts:
                target_concept = tech_eval.missing_concepts[0]
            elif tech_eval.weaknesses:
                target_concept = tech_eval.weaknesses[0]
            else:
                target_concept = "elaboration on technical trade-offs"

            recommendation = (
                f"Candidate scored {avg_score:.1f} (below threshold {self.score_threshold:.1f}). "
                f"Probe specifically into: {target_concept}."
            )

            logger.info(f"Score below threshold ({avg_score:.1f} < {self.score_threshold:.1f}). Decision: ASK_TARGETED_FOLLOW_UP.")
            return OptimizerResult(
                technical_score=merged.technical_score,
                communication_score=merged.communication_score,
                average_score=avg_score,
                decision=OptimizerDecision.ASK_TARGETED_FOLLOW_UP,
                follow_up_recommendation=recommendation,
                feedback_summary=tech_eval.technical_feedback or "Answer needs deeper elaboration.",
                follow_up_target=target_concept,
            )

        # Rule 3: Score satisfies threshold -> proceed
        logger.info(f"Score meets threshold ({avg_score:.1f} >= {self.score_threshold:.1f}). Decision: PROCEED_NEXT_QUESTION.")
        return OptimizerResult(
            technical_score=merged.technical_score,
            communication_score=merged.communication_score,
            average_score=avg_score,
            decision=OptimizerDecision.PROCEED_NEXT_QUESTION,
            follow_up_recommendation=None,
            feedback_summary="Proficient response. Ready for next question.",
            follow_up_target=None,
        )
