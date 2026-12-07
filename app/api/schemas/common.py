from enum import Enum


class InterviewType(str, Enum):
    """Supported interview types."""
    TECHNICAL = "technical"
    BEHAVIORAL = "behavioral"
    MIXED = "mixed"


class ExperienceLevel(str, Enum):
    """Candidate experience levels."""
    ENTRY = "entry"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    PRINCIPAL = "principal"


class InterviewStatus(str, Enum):
    """Lifecycle statuses for an interview session."""
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class QuestionStatus(str, Enum):
    """Lifecycle statuses for individual interview questions."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    ANSWERED = "answered"
    SKIPPED = "skipped"


class QuestionType(str, Enum):
    """Types of questions asked during an interview."""
    TECHNICAL = "technical"
    BEHAVIORAL = "behavioral"
    SITUATIONAL = "situational"
    SYSTEM_DESIGN = "system_design"
    CODING = "coding"


class CandidateIntent(str, Enum):
    """Classified candidate intent."""
    ANSWER = "ANSWER"
    UNCLEAR = "UNCLEAR"
    HINT = "HINT"
    REPEAT = "REPEAT"
    SKIP = "SKIP"
    END = "END"


class OptimizerDecision(str, Enum):
    """Score & Loop Optimizer decision."""
    ASK_TARGETED_FOLLOW_UP = "ASK_TARGETED_FOLLOW_UP"
    PROCEED_NEXT_QUESTION = "PROCEED_NEXT_QUESTION"
