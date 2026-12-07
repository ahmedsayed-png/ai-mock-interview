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


class RoadmapGenerateRequest(BaseModel):
    candidate_id: Optional[str] = None
    skill_gap_analysis_id: Optional[str] = None
    resume_analysis_id: Optional[str] = None
    session_id: Optional[str] = None
    job_role: Optional[str] = None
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
