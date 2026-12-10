from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.api.schemas.common import CandidateIntent, OptimizerDecision


class IntentClassificationResult(BaseModel):
    """Structured output for candidate intent classification."""
    intent: CandidateIntent = Field(description="Classified intent of the candidate message")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score of classification")
    reasoning: str = Field(description="Brief justification for classification decision")


class TechnicalEvaluation(BaseModel):
    """Structured evaluation focusing strictly on technical depth and correctness."""
    score: float = Field(ge=0.0, le=10.0, description="Technical score from 0.0 to 10.0")
    strengths: List[str] = Field(description="Accurate and strong technical points mentioned")
    weaknesses: List[str] = Field(description="Technical errors, inaccuracies, or misconceptions")
    missing_concepts: List[str] = Field(description="Core expected elements that were omitted")
    technical_feedback: str = Field(description="Actionable technical feedback for candidate")


class CommunicationEvaluation(BaseModel):
    """Structured evaluation focusing strictly on clarity, structure, and communication."""
    score: float = Field(ge=0.0, le=10.0, description="Communication score from 0.0 to 10.0")
    clarity_notes: str = Field(description="Observations on verbal clarity and conciseness")
    strengths: List[str] = Field(description="Communication strengths demonstrated")
    weaknesses: List[str] = Field(description="Communication weaknesses or disorganization")
    problem_solving_observations: str = Field(description="Assessment of structured problem-solving approach")


class MergedEvaluation(BaseModel):
    """Combined technical and communication evaluations with calculated average score."""
    technical_score: float = Field(ge=0.0, le=10.0)
    communication_score: float = Field(ge=0.0, le=10.0)
    average_score: float = Field(ge=0.0, le=10.0)
    technical_evaluation: TechnicalEvaluation
    communication_evaluation: CommunicationEvaluation


class OptimizerResult(BaseModel):
    """Structured decision output from Score & Loop Optimizer."""
    technical_score: float = Field(ge=0.0, le=10.0)
    communication_score: float = Field(ge=0.0, le=10.0)
    average_score: float = Field(ge=0.0, le=10.0)
    decision: OptimizerDecision = Field(description="Next routing step: follow-up or proceed")
    follow_up_recommendation: Optional[str] = Field(default=None, description="Recommended focus for follow-up")
    feedback_summary: str = Field(description="Summary feedback explaining decision")
    follow_up_target: Optional[str] = Field(default=None, description="Specific concept or weakness to target")


class SkillAnalysisItem(BaseModel):
    """Skill-level performance analysis."""
    skill: str
    score: float
    feedback: str


class QuestionPerformanceItem(BaseModel):
    """Summary of performance on an individual question."""
    question_index: int
    question_text: str
    status: str
    score: Optional[float] = None
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)


class FinalReportStructured(BaseModel):
    """Structured output for final comprehensive interview evaluation report."""
    summary: str = Field(description="Executive summary of the candidate's interview performance")
    overall_score: float = Field(ge=0.0, le=10.0, description="Overall average score (0-10)")
    technical_score: float = Field(ge=0.0, le=10.0, description="Aggregate technical score")
    communication_score: float = Field(ge=0.0, le=10.0, description="Aggregate communication score")
    problem_solving_assessment: str = Field(description="Evaluation of candidate's problem-solving method")
    strengths: List[str] = Field(description="Key strengths demonstrated across questions")
    weaknesses: List[str] = Field(description="Key areas needing improvement")
    skill_analysis: List[SkillAnalysisItem] = Field(default_factory=list, description="Skill breakdown")
    question_performance: List[QuestionPerformanceItem] = Field(default_factory=list, description="Question breakdown")
    recommendations: List[str] = Field(description="Actionable career and technical recommendations")
    learning_plan: Dict[str, Any] = Field(description="Personalized step-by-step learning roadmap")
    suggested_revision_topics: List[str] = Field(description="Topics recommended for study and revision")
    final_feedback: str = Field(description="Encouraging and constructive concluding feedback")


class AdaptiveAction(str, Enum):
    """Structured decision actions for the adaptive interview decision node."""
    NEXT_EXISTING_QUESTION = "NEXT_EXISTING_QUESTION"
    GENERATE_ADAPTIVE_QUESTION = "GENERATE_ADAPTIVE_QUESTION"
    REVISIT_WEAK_TOPIC = "REVISIT_WEAK_TOPIC"
    INCREASE_DIFFICULTY = "INCREASE_DIFFICULTY"
    DECREASE_DIFFICULTY = "DECREASE_DIFFICULTY"
    COMPLETE_INTERVIEW = "COMPLETE_INTERVIEW"


class DifficultyDirection(str, Enum):
    """Direction of difficulty adjustment across interview turns."""
    INCREASE = "increase"
    MAINTAIN = "maintain"
    DECREASE = "decrease"


class AdaptiveDecision(BaseModel):
    """Validated structured output from the adaptive interview decision node."""
    action: AdaptiveAction = Field(description="Chosen next step for the interview")
    difficulty_direction: DifficultyDirection = Field(
        default=DifficultyDirection.MAINTAIN,
        description="Whether to increase, maintain, or decrease difficulty",
    )
    target_difficulty: str = Field(
        default="medium",
        description="Target difficulty level: easy, medium, hard, or advanced",
    )
    target_competency: Optional[str] = Field(
        default=None,
        description="Target skill or competency to assess next",
    )
    target_question_index: Optional[int] = Field(
        default=None,
        description="Index of an existing unused planned question if selecting one",
    )
    reasoning: str = Field(
        default="",
        description="Concise justification based on performance trends, strengths, and weaknesses",
    )
    requested_tool: Optional[str] = Field(
        default=None,
        description="Optional tool name to invoke before finalizing decision",
    )
    requested_tool_args: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Optional arguments for requested_tool",
    )


class AdaptiveQuestionPayload(BaseModel):
    """Structured output for generating an adaptive non-duplicate interview question."""
    question_text: str = Field(min_length=5, description="Full prompt text for the adapted question")
    skill: str = Field(min_length=2, description="Target skill or competency evaluated")
    difficulty: str = Field(description="Difficulty rating: easy, medium, hard, or advanced")
    question_type: str = Field(description="Type of question (technical, behavioral, situational, etc.)")
    expected_answer_elements: List[str] = Field(
        min_length=1,
        description="Key points or concepts expected in a strong answer",
    )
    evaluation_criteria: List[str] = Field(
        min_length=1,
        description="Scoring criteria / rubric for evaluating the adapted question",
    )
