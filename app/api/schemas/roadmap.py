from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class LearningResourceItem(BaseModel):
    title: str
    resource_type: Literal["official_docs", "tutorial", "article", "course", "practical_exercise"]
    source: str
    url: Optional[str] = Field(
        default=None,
        description="Verified URL only; null if unverified",
    )


class RoadmapTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    roadmap_id: str
    task_key: str
    phase_number: int
    week_number: int
    title: str
    description: str
    skill_name: str
    skill_category: str
    priority: str
    difficulty: str
    estimated_minutes: int
    learning_objectives: List[str] = Field(default_factory=list)
    instructions: str
    practical_exercise: Optional[str] = None
    completion_criteria: str
    resources: List[Dict[str, Any]] = Field(default_factory=list)
    status: str
    progress_notes: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class CareerTrackSuggestion(BaseModel):
    track_name: str
    short_description: str
    required_skills: List[str] = Field(default_factory=list)
    user_has_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    estimated_difficulty: Literal["beginner", "intermediate", "advanced"] = "intermediate"
    estimated_duration: str = "6-8 weeks"
    recommendation_reason: str = ""
    is_top_recommended: bool = False


class RoadmapConfiguration(BaseModel):
    skill_level: Literal["beginner", "intermediate", "advanced"] = "intermediate"
    learning_goal: str = Field(default="Master core skills and build production projects", min_length=3, max_length=300)
    hours_per_week: int = Field(default=8, ge=1, le=80)
    preferred_duration_weeks: int = Field(default=8, ge=1, le=52)
    learning_preference: Literal["theory", "practical", "balanced"] = "balanced"


class RoadmapAnalyzeRequest(BaseModel):
    candidate_id: Optional[str] = None
    job_title: Optional[str] = Field(default=None, max_length=160)
    resume_id: Optional[str] = None
    resume_analysis_id: Optional[str] = None
    skill_gap_analysis_id: Optional[str] = None


class RoadmapSelectTrackRequest(BaseModel):
    track_name: str = Field(..., min_length=2, max_length=160)
    custom_track_description: Optional[str] = Field(default=None, max_length=600)
    candidate_id: Optional[str] = None


class RoadmapConfigureRequest(RoadmapConfiguration):
    candidate_id: Optional[str] = None


class RoadmapGenerateConfirmedRequest(BaseModel):
    candidate_id: Optional[str] = None
    regenerate: bool = True


class RoadmapWorkflowResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    candidate_id: str
    input_source: str
    original_job_title: Optional[str] = None
    resume_id: Optional[str] = None
    resume_analysis_id: Optional[str] = None
    skill_gap_analysis_id: Optional[str] = None
    extracted_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    experience_level: str = "mid"
    suggested_tracks: List[CareerTrackSuggestion] = Field(default_factory=list)
    selected_track: Optional[Dict[str, Any]] = None
    selection_confirmed_at: Optional[datetime] = None
    roadmap_config: Optional[Dict[str, Any]] = None
    workflow_status: str
    roadmap_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class RoadmapGenerateRequest(BaseModel):
    candidate_id: Optional[str] = None
    skill_gap_analysis_id: Optional[str] = None
    resume_analysis_id: Optional[str] = None
    session_id: Optional[str] = None
    job_role: Optional[str] = None
    workflow_session_id: Optional[str] = None
    confirmed_track_selection: bool = False
    roadmap_config: Optional[RoadmapConfiguration] = None
    regenerate: bool = True


class RoadmapTaskUpdateRequest(BaseModel):
    status: Literal["not_started", "in_progress", "completed"]
    progress_notes: Optional[str] = Field(default=None, max_length=2000)
    candidate_id: Optional[str] = None


class LearningRoadmapResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    candidate_id: str
    skill_gap_analysis_id: Optional[str] = None
    resume_analysis_id: Optional[str] = None
    session_id: Optional[str] = None
    job_role: str
    version: int
    title: str
    overview: str
    target_skills: List[Dict[str, Any]] = Field(default_factory=list)
    phases: List[Dict[str, Any]] = Field(default_factory=list)
    estimated_total_hours: float
    overall_progress_pct: float
    is_active: bool
    workflow_session_id: Optional[str] = None
    selected_track_name: Optional[str] = None
    selected_track_description: Optional[str] = None
    roadmap_config: Optional[Dict[str, Any]] = None
    selection_confirmed_at: Optional[datetime] = None
    irrelevant_completed_tasks: List[Dict[str, Any]] = Field(default_factory=list)
    tasks: List[RoadmapTaskResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class RoadmapProgressResponse(BaseModel):
    roadmap_id: str
    version: int
    job_role: str
    total_tasks: int
    completed_tasks: int
    in_progress_tasks: int
    not_started_tasks: int
    overall_progress_pct: float
    estimated_remaining_hours: float
    skill_progress: List[Dict[str, Any]] = Field(default_factory=list)


class RoadmapHistoryResponse(BaseModel):
    items: List[LearningRoadmapResponse]
    total: int
