import uuid
from typing import Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import ValidationError

from app.api.schemas.interview import (
    InterviewCreateRequest,
    InterviewPlan,
    PlannedQuestion,
)
from app.core.config import settings
from app.core.logging import get_logger
from app.prompts.planner import PLANNER_SYSTEM_PROMPT, PLANNER_USER_PROMPT

logger = get_logger(__name__)


class PlannerError(Exception):
    """Exception raised when interview planning fails."""
    pass


class InterviewPlanner:
    """Agent responsible for designing tailored, structured interview plans using Gemini and LangChain."""

    def __init__(
        self,
        llm: Optional[BaseChatModel] = None,
        max_retries: int = 3,
    ):
        self.max_retries = max_retries
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        """Initialize or return the underlying LLM."""
        if self._custom_llm is not None:
            return self._custom_llm

        if not settings.GEMINI_API_KEY:
            raise PlannerError(
                "GEMINI_API_KEY is not configured. Please set GEMINI_API_KEY in your environment or .env file."
            )

        return ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=0.3,
        )

    def plan_interview(self, request: InterviewCreateRequest) -> InterviewPlan:
        """Generate a validated interview plan matching the candidate's profile and requirements."""
        logger.info(
            f"Generating interview plan for '{request.candidate_name}' - {request.job_role} "
            f"({request.experience_level.value}), {request.number_of_questions} questions, "
            f"type={request.interview_type.value}"
        )

        base_llm = self._get_llm()
        structured_llm = base_llm.with_structured_output(InterviewPlan)

        formatted_system_prompt = PLANNER_SYSTEM_PROMPT.format(
            job_role=request.job_role,
            experience_level=request.experience_level.value,
            interview_type=request.interview_type.value,
            language=request.language,
            number_of_questions=request.number_of_questions,
            max_index=request.number_of_questions - 1,
        )

        formatted_user_prompt = PLANNER_USER_PROMPT.format(
            candidate_name=request.candidate_name,
            job_role=request.job_role,
            experience_level=request.experience_level.value,
            interview_type=request.interview_type.value,
            language=request.language,
            number_of_questions=request.number_of_questions,
            interview_duration=request.interview_duration or (request.number_of_questions * 6),
        )

        messages = [
            SystemMessage(content=formatted_system_prompt),
            HumanMessage(content=formatted_user_prompt),
        ]

        last_exception = None

        for attempt in range(1, self.max_retries + 1):
            try:
                logger.debug(f"Calling Gemini structured output (attempt {attempt}/{self.max_retries})")
                raw_result = structured_llm.invoke(messages)

                # If result is already an InterviewPlan instance
                if isinstance(raw_result, InterviewPlan):
                    plan = raw_result
                elif isinstance(raw_result, dict):
                    plan = InterviewPlan.model_validate(raw_result)
                else:
                    raise PlannerError(f"Unexpected output type from LLM: {type(raw_result)}")

                # Validate and normalize question attributes
                plan = self._validate_and_normalize_plan(plan, request)
                logger.info(
                    f"Successfully generated plan with {len(plan.questions)} questions across "
                    f"{len(plan.target_skills)} skills."
                )
                return plan

            except (ValidationError, ValueError, PlannerError) as err:
                last_exception = err
                logger.warning(
                    f"Interview plan validation failed on attempt {attempt}/{self.max_retries}: {err}"
                )
                if attempt < self.max_retries:
                    # Provide feedback on retry
                    messages.append(
                        HumanMessage(
                            content=(
                                f"Previous attempt failed with validation error: {err}. "
                                f"Please regenerate a valid plan with exactly {request.number_of_questions} "
                                f"sequential questions adhering strictly to the schema."
                            )
                        )
                    )
            except Exception as err:
                last_exception = err
                logger.error(
                    f"LLM API invocation error on attempt {attempt}/{self.max_retries}: {err}",
                    exc_info=True,
                )

        raise PlannerError(
            f"Failed to generate valid interview plan after {self.max_retries} attempts. Last error: {last_exception}"
        )

    def _validate_and_normalize_plan(
        self,
        plan: InterviewPlan,
        request: InterviewCreateRequest,
    ) -> InterviewPlan:
        """Verify business constraints and normalize question indices and IDs."""
        if not plan.questions:
            raise PlannerError("Generated interview plan contains no questions.")

        normalized_questions = []
        for idx, q in enumerate(plan.questions):
            q_id = q.question_id if q.question_id and len(q.question_id) > 2 else str(uuid.uuid4())
            normalized_q = PlannedQuestion(
                question_id=q_id,
                question_index=idx,
                question_text=q.question_text.strip(),
                skill=q.skill.strip(),
                difficulty=q.difficulty.strip(),
                question_type=q.question_type.strip(),
                expected_answer_elements=[e.strip() for e in q.expected_answer_elements if e.strip()],
                evaluation_criteria=[c.strip() for c in q.evaluation_criteria if c.strip()],
            )
            if not normalized_q.expected_answer_elements:
                normalized_q.expected_answer_elements = ["Covers core domain knowledge accurately"]
            if not normalized_q.evaluation_criteria:
                normalized_q.evaluation_criteria = ["Clarity, technical correctness, completeness"]
            normalized_questions.append(normalized_q)

        # Ensure question count matches requested count if possible
        if len(normalized_questions) != request.number_of_questions:
            logger.warning(
                f"Generated question count ({len(normalized_questions)}) differed from requested "
                f"({request.number_of_questions}). Adjusting slice."
            )
            if len(normalized_questions) > request.number_of_questions:
                normalized_questions = normalized_questions[: request.number_of_questions]

        # Extract target skills from competencies and questions if empty
        target_skills = plan.target_skills
        if not target_skills:
            target_skills = list({q.skill for q in normalized_questions})

        return InterviewPlan(
            competencies=plan.competencies,
            target_skills=target_skills,
            questions=normalized_questions,
            estimated_duration_minutes=plan.estimated_duration_minutes or (request.interview_duration or len(normalized_questions) * 6),
            summary=plan.summary.strip(),
        )
