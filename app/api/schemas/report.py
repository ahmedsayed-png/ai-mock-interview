from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class EvaluationReportResponse(BaseModel):
    """Response representation of an interview evaluation report."""
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    overall_score: Optional[float] = None
    technical_score: Optional[float] = None
    communication_score: Optional[float] = None
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    learning_plan: Optional[Any] = None
    full_report: Optional[str] = None
    created_at: datetime
