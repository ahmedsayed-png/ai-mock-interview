from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class ResumeProfileExtracted(BaseModel):
    """Structured candidate profile extracted strictly from resume text."""

    candidate_summary: str = Field(default="", description="Brief factual summary based only on resume text")
    years_of_experience_estimate: Optional[float] = Field(
        default=None, description="Estimated years of professional experience if stated"
    )
    technical_skills: List[str] = Field(default_factory=list)
    soft_skills: List[str] = Field(default_factory=list)
    tools_and_technologies: List[str] = Field(default_factory=list)
    work_experience: List[Dict[str, Any]] = Field(default_factory=list)
    projects: List[Dict[str, Any]] = Field(default_factory=list)
    education: List[Dict[str, Any]] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)
    achievements: List[str] = Field(default_factory=list)


class JobDescriptionExtracted(BaseModel):
    """Structured requirements extracted from an ERPNext Job Opening or manual JD."""

    job_title: str = Field(default="Target Role")
    required_skills: List[str] = Field(default_factory=list)
    preferred_skills: List[str] = Field(default_factory=list)
    experience_requirements: List[str] = Field(default_factory=list)
    education_requirements: List[str] = Field(default_factory=list)
    responsibilities: List[str] = Field(default_factory=list)
    technical_qualifications: List[str] = Field(default_factory=list)
    role_specific_requirements: List[str] = Field(default_factory=list)


class SkillMatchItem(BaseModel):
    skill: str
    requirement_type: Literal["required", "preferred", "general"] = "required"
    status: Literal[
        "explicitly_present",
        "partially_demonstrated",
        "missing",
        "undetermined",
    ]
    evidence: str = Field(default="", description="Direct quote or factual reference from resume")


class MissingRequirementItem(BaseModel):
    requirement: str
    category: str = "skills"
    status: Literal["missing", "partially_demonstrated", "undetermined"] = "missing"
    note: str = ""


class ResumeSuggestionItem(BaseModel):
    category: Literal[
        "highlight_skill",
        "emphasize_project",
        "missing_keyword",
        "clarify_experience",
        "quantify_achievement",
    ]
    title: str
    suggestion: str
    evidence_basis: str = Field(
        default="", description="Existing resume item this suggestion builds on (never fabricated)"
    )


class ResumeMatchLLMResult(BaseModel):
    """Structured LLM output for qualitative resume vs JD matching."""

    matching_skills: List[SkillMatchItem] = Field(default_factory=list)
    missing_requirements: List[MissingRequirementItem] = Field(default_factory=list)
    weakly_evidenced_skills: List[SkillMatchItem] = Field(default_factory=list)
    experience_comparison: Dict[str, Any] = Field(default_factory=dict)
    education_comparison: Dict[str, Any] = Field(default_factory=dict)
    relevant_projects: List[Dict[str, Any]] = Field(default_factory=list)
    keywords_found: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    resume_suggestions: List[ResumeSuggestionItem] = Field(default_factory=list)
    role_prep_recommendations: List[str] = Field(default_factory=list)
    match_summary: str = Field(default="")


class ResumeUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    candidate_id: str
    candidate_name: Optional[str] = None
    original_filename: str
    content_type: str
    file_size_bytes: int
    extraction_status: str
    parsed_profile: Optional[ResumeProfileExtracted] = None
    created_at: datetime


class ResumeListResponse(BaseModel):
    items: List[ResumeUploadResponse]
    total: int


class ResumeAnalyzeRequest(BaseModel):
    candidate_id: Optional[str] = None
    erpnext_job_opening: Optional[str] = None
    job_title: Optional[str] = Field(default=None, max_length=200)
    job_description: Optional[str] = Field(default=None, max_length=25000)
    force_reanalyze: bool = False


class ResumeJobAnalysisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    resume_id: str
    candidate_id: str
    job_source: str
    erpnext_job_opening: Optional[str] = None
    job_title: str
    extracted_jd: Optional[Dict[str, Any]] = None
    overall_match_score: float
    required_skills_match_score: float
    preferred_skills_match_score: float
    experience_match_score: float
    education_match_score: Optional[float] = None
    project_match_score: Optional[float] = None
    matching_skills: List[Dict[str, Any]] = Field(default_factory=list)
    missing_requirements: List[Dict[str, Any]] = Field(default_factory=list)
    weakly_evidenced_skills: List[Dict[str, Any]] = Field(default_factory=list)
    experience_comparison: Dict[str, Any] = Field(default_factory=dict)
    education_comparison: Dict[str, Any] = Field(default_factory=dict)
    relevant_projects: List[Dict[str, Any]] = Field(default_factory=list)
    keywords_found: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    resume_suggestions: List[Dict[str, Any]] = Field(default_factory=list)
    role_prep_recommendations: List[str] = Field(default_factory=list)
    match_summary: str
    scoring_rubric: Dict[str, Any] = Field(default_factory=dict)
    advisory_notice: str
    created_at: datetime


class ResumeAnalysisListResponse(BaseModel):
    items: List[ResumeJobAnalysisResponse]
    total: int


class ResumeCompareRequest(BaseModel):
    analysis_ids: List[str] = Field(..., min_length=2, max_length=10)
    candidate_id: Optional[str] = None


class ResumeCompareResponse(BaseModel):
    resume_id: Optional[str] = None
    comparisons: List[Dict[str, Any]]
    best_match_analysis_id: Optional[str] = None
    summary: str
