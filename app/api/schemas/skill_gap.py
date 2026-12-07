from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

SkillCategory = Literal[
    "Technical Skills",
    "Problem-Solving Skills",
    "Communication Skills",
    "Role-Specific Skills",
]


class SkillGapItem(BaseModel):
    skill_name: str
    category: SkillCategory
    current_proficiency: Optional[float] = Field(
        default=None, ge=0.0, le=100.0, description="0-100 score only when sufficient evidence exists"
    )
    expected_proficiency: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    gap_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    evaluation_basis: Literal["directly_evaluated", "inferred", "unevaluated"] = "unevaluated"
    evidence_source: Literal["interview", "resume", "both", "none"] = "none"
    supporting_evidence: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)


class SkillGapLLMSynthesis(BaseModel):
    """Structured LLM synthesis of qualitative strengths, weaknesses, and recommendations."""
    summary: str = ""
    inferred_and_contextual_skills: List[SkillGapItem] = Field(default_factory=list)
    overall_recommendations: List[str] = Field(default_factory=list)


class SkillGapGenerateRequest(BaseModel):
    session_id: str
    resume_analysis_id: Optional[str] = None
    candidate_id: Optional[str] = None
    force_regenerate: bool = False


class SkillGapAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    candidate_id: str
    job_role: str
    erpnext_job_opening: Optional[str] = None
    resume_analysis_id: Optional[str] = None
    overall_readiness_score: float
    skill_breakdown: List[SkillGapItem] = Field(default_factory=list)
    strongest_skills: List[Dict[str, Any]] = Field(default_factory=list)
    weakest_skills: List[Dict[str, Any]] = Field(default_factory=list)
    critical_skill_gaps: List[Dict[str, Any]] = Field(default_factory=list)
    skills_meeting_expectations: List[str] = Field(default_factory=list)
    skills_requiring_improvement: List[str] = Field(default_factory=list)
    summary: str
    created_at: datetime
    updated_at: datetime
