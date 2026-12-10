from typing import Any, Dict, List, Optional
from typing_extensions import TypedDict


class InterviewState(TypedDict, total=False):
    """LangGraph state representation for the AI Mock Interview engine."""

    # Session identification & configuration
    session_id: str
    candidate_name: str
    job_role: str
    experience_level: str
    interview_type: str
    language: str
    number_of_questions: int

    # Structured plan & question tracking
    interview_plan: Optional[Dict[str, Any]]
    current_question_index: int
    current_question: Optional[Dict[str, Any]]

    # Interaction & evaluation data
    candidate_answer: Optional[str]
    intent: Optional[str]
    technical_evaluation: Optional[Dict[str, Any]]
    communication_evaluation: Optional[Dict[str, Any]]
    average_score: Optional[float]
    optimizer_decision: Optional[str]
    follow_up_count: int
    follow_up_target: Optional[str]

    # History & aggregated results
    conversation_history: List[Dict[str, Any]]
    question_results: List[Dict[str, Any]]
    skipped_questions: List[int]
    completed_questions: List[int]

    # Adaptive interview control
    current_difficulty: Optional[str]
    adaptive_decision: Optional[Dict[str, Any]]
    asked_question_texts: List[str]
    agent_iterations: int

    # Priority 3: Tool calling, cognitive memory, and execution observability
    pending_tool_call: Optional[Dict[str, Any]]
    tool_results: List[Dict[str, Any]]
    tool_calls_this_turn: int
    candidate_memory: Optional[Dict[str, Any]]
    execution_trace: List[Dict[str, Any]]

    # Current response message returned to candidate
    response_message: Optional[str]
    evaluation_summary: Optional[Dict[str, Any]]

    # Lifecycle status & final report
    interview_status: str
    final_report: Optional[Dict[str, Any]]

    # ERPNext Recruitment Context
    candidate_email: Optional[str]
    erpnext_job_opening: Optional[str]
    erpnext_job_applicant: Optional[str]
    erpnext_required_skills: Optional[List[str]]
