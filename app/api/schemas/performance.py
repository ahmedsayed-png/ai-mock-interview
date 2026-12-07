from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CompletedInterviewSummary(BaseModel):
    session_id: str
    candidate_name: str
    candidate_email: Optional[str] = None
    job_role: str
    experience_level: str
    interview_type: str
    completed_at: Optional[datetime] = None
    created_at: datetime
    overall_score: Optional[float] = None
    technical_score: Optional[float] = None
    communication_score: Optional[float] = None
    evaluated_skills: Dict[str, float] = Field(default_factory=dict)
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)


class PerformanceHistoryResponse(BaseModel):
    items: List[CompletedInterviewSummary]
    total: int


class PerformanceTrendPoint(BaseModel):
    session_id: str
    date: datetime
    job_role: str
    interview_type: str
    overall_score: Optional[float] = None
    technical_score: Optional[float] = None
    communication_score: Optional[float] = None


class SkillTrendItem(BaseModel):
    skill: str
    first_score: float
    latest_score: float
    delta: float
    appearances: int
    history: List[Dict[str, Any]] = Field(default_factory=list)


class PerformanceTrendsResponse(BaseModel):
    total_completed_interviews: int
    has_sufficient_data: bool
    trend_points: List[PerformanceTrendPoint] = Field(default_factory=list)
    skill_trends: List[SkillTrendItem] = Field(default_factory=list)
    improved_skills: List[SkillTrendItem] = Field(default_factory=list)
    declined_skills: List[SkillTrendItem] = Field(default_factory=list)
    repeated_weaknesses: List[Dict[str, Any]] = Field(default_factory=list)
    summary: str


class PerformanceCompareRequest(BaseModel):
    session_ids: List[str] = Field(..., min_length=2, max_length=10)
    candidate_id: Optional[str] = None


class PerformanceCompareResponse(BaseModel):
    sessions: List[CompletedInterviewSummary]
    is_directly_comparable: bool
    comparability_warnings: List[str] = Field(default_factory=list)
    score_deltas: Dict[str, Optional[float]] = Field(default_factory=dict)
    skill_comparison: List[Dict[str, Any]] = Field(default_factory=list)
    question_level_comparison: List[Dict[str, Any]] = Field(default_factory=list)
    summary: str
