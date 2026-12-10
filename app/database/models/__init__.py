"""Database models for AI Mock Interview Simulator."""

from app.database.connection import Base
from app.database.models.interview_session import InterviewSession
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.erpnext_sync import ErpNextSyncRecord
from app.database.models.governance import AuditLog, HumanApprovalRequest, LLMUsageMetric
from app.database.models.resume import Resume, ResumeJobAnalysis
from app.database.models.skill_gap import SkillGapAnalysis
from app.database.models.learning_roadmap import LearningRoadmap, LearningRoadmapTask, RoadmapWorkflowSession
from app.database.models.question_history import InterviewQuestionHistory
from app.database.models.agent_activity import AgentActivityEvent

__all__ = [
    "Base",
    "InterviewSession",
    "InterviewQuestion",
    "InterviewAnswer",
    "EvaluationReport",
    "ErpNextSyncRecord",
    "HumanApprovalRequest",
    "AuditLog",
    "LLMUsageMetric",
    "Resume",
    "ResumeJobAnalysis",
    "SkillGapAnalysis",
    "LearningRoadmap",
    "LearningRoadmapTask",
    "RoadmapWorkflowSession",
    "InterviewQuestionHistory",
    "AgentActivityEvent",
]
