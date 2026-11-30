from typing import Any, Dict, List
from langchain_core.tools import tool
from pydantic import BaseModel, Field


class StatisticsInput(BaseModel):
    """Input for calculating interview scoring statistics."""
    technical_scores: List[float] = Field(description="List of technical scores (0-10)")
    communication_scores: List[float] = Field(description="List of communication scores (0-10)")
    total_planned_questions: int = Field(ge=1, description="Total planned question count")
    skipped_count: int = Field(default=0, ge=0, description="Number of skipped questions")


@tool(args_schema=StatisticsInput)
def calculate_interview_statistics(
    technical_scores: List[float],
    communication_scores: List[float],
    total_planned_questions: int,
    skipped_count: int = 0,
) -> Dict[str, Any]:
    """Calculate aggregated scoring statistics and completion metrics for an interview."""
    answered_count = len(technical_scores)
    if answered_count == 0:
        return {
            "answered_count": 0,
            "skipped_count": skipped_count,
            "completion_rate": 0.0,
            "average_technical_score": 0.0,
            "average_communication_score": 0.0,
            "overall_average_score": 0.0,
        }

    avg_tech = sum(technical_scores) / answered_count
    avg_comm = sum(communication_scores) / answered_count
    overall = (avg_tech + avg_comm) / 2.0
    completion_rate = (answered_count / total_planned_questions) * 100.0

    return {
        "answered_count": answered_count,
        "skipped_count": skipped_count,
        "completion_rate": round(completion_rate, 1),
        "average_technical_score": round(avg_tech, 2),
        "average_communication_score": round(avg_comm, 2),
        "overall_average_score": round(overall, 2),
    }


class FormatHistoryInput(BaseModel):
    """Input for formatting conversation history turns."""
    conversation_history: List[Dict[str, Any]] = Field(description="Raw list of conversation message dicts")


@tool(args_schema=FormatHistoryInput)
def format_interview_history(conversation_history: List[Dict[str, Any]]) -> str:
    """Format an interview conversation history into a structured chronological transcript."""
    formatted_turns = []
    for turn in conversation_history:
        role = turn.get("role", "speaker").capitalize()
        content = turn.get("content", "").strip()
        formatted_turns.append(f"[{role}]: {content}")
    return "\n\n".join(formatted_turns)
