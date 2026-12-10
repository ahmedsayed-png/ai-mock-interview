import uuid
from typing import TYPE_CHECKING, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError

from app.api.schemas.interview import (
    InterviewCreateRequest,
    InterviewPlan,
    PlannedQuestion,
)
from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import QuotaExhaustedError, get_routed_chat_model, invoke_structured_llm
from app.prompts.planner import PLANNER_SYSTEM_PROMPT, PLANNER_USER_PROMPT

if TYPE_CHECKING:
    from app.services.job_profile_service import RichJobProfile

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
        """Initialize or return the underlying routed LLM."""
        if self._custom_llm is not None:
            return self._custom_llm

        try:
            return get_routed_chat_model(
                agent_name="InterviewPlanner",
                temperature=0.3,
                requires_structured_output=True,
            )
        except Exception as exc:
            raise PlannerError(
                f"No eligible LLM API key configured for InterviewPlanner: {exc}"
            ) from exc

    def plan_interview(
        self,
        request: InterviewCreateRequest,
        job_profile: Optional["RichJobProfile"] = None,
        excluded_questions: Optional[List[str]] = None,
        uncovered_skills: Optional[List[str]] = None,
    ) -> InterviewPlan:
        """Generate a validated interview plan matching the candidate's profile and requirements."""
        effective_role = job_profile.job_title if job_profile else (request.job_role or "Software Engineer")
        logger.info(
            f"Generating interview plan for '{request.candidate_name}' - {effective_role} "
            f"({request.experience_level.value}), {request.number_of_questions} questions, "
            f"type={request.interview_type.value}"
        )

        base_llm = self._get_llm()

        formatted_system_prompt = PLANNER_SYSTEM_PROMPT.format(
            job_role=effective_role,
            experience_level=request.experience_level.value,
            interview_type=request.interview_type.value,
            language=request.language,
            number_of_questions=request.number_of_questions,
            max_index=request.number_of_questions - 1,
        )

        erpnext_context = self._build_erpnext_context(job_profile)
        exclusion_context = self._build_exclusion_context(excluded_questions, uncovered_skills)

        formatted_user_prompt = PLANNER_USER_PROMPT.format(
            candidate_name=request.candidate_name,
            job_role=effective_role,
            experience_level=request.experience_level.value,
            interview_type=request.interview_type.value,
            language=request.language,
            number_of_questions=request.number_of_questions,
            interview_duration=request.interview_duration or (request.number_of_questions * 6),
            erpnext_context=erpnext_context,
            exclusion_context=exclusion_context,
        )

        messages = [
            SystemMessage(content=formatted_system_prompt),
            HumanMessage(content=formatted_user_prompt),
        ]

        last_exception = None

        for attempt in range(1, self.max_retries + 1):
            try:
                logger.debug(f"Calling Gemini structured output (attempt {attempt}/{self.max_retries})")
                plan, _ = invoke_structured_llm(
                    base_llm,
                    InterviewPlan,
                    messages,
                    agent_name="InterviewPlanner",
                )

                # Validate and normalize question attributes
                plan = self._validate_and_normalize_plan(
                    plan,
                    request,
                    job_profile=job_profile,
                    excluded_questions=excluded_questions,
                )
                logger.info(
                    f"Successfully generated plan with {len(plan.questions)} questions across "
                    f"{len(plan.target_skills)} skills."
                )
                return plan

            except QuotaExhaustedError as err:
                raise PlannerError(f"Gemini quota exhausted while planning interview: {err}") from err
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

    def _build_erpnext_context(self, job_profile: Optional["RichJobProfile"]) -> str:
        """Build structured ERPNext Job Opening requirements context for the planner prompt."""
        if not job_profile:
            return ""
        lines = [
            "ERPNext Job Opening Profile (Authoritative Role Specification):",
            f"- Job Opening ID: {job_profile.job_opening_id}",
            f"- Title: {job_profile.job_title}",
            f"- Designation: {job_profile.designation}",
            f"- Category: {job_profile.category}",
            f"- Experience Level: {job_profile.experience_level}",
        ]
        if job_profile.technical_skills:
            lines.append(f"- Required Technical Skills: {', '.join(job_profile.technical_skills[:16])}")
        if job_profile.soft_skills:
            lines.append(f"- Required Soft Skills: {', '.join(job_profile.soft_skills[:8])}")
        if job_profile.tools:
            lines.append(f"- Tools & Technologies: {', '.join(job_profile.tools[:10])}")
        if job_profile.competencies:
            lines.append(f"- Core Competencies: {', '.join(job_profile.competencies[:8])}")
        if job_profile.responsibilities:
            lines.append(f"- Key Responsibilities: {'; '.join(job_profile.responsibilities[:5])}")
        lines.append(
            "Align every planned question, target skill, and evaluation criterion directly to this ERPNext profile."
        )
        return "\n".join(lines)

    def _build_exclusion_context(
        self,
        excluded_questions: Optional[List[str]],
        uncovered_skills: Optional[List[str]],
    ) -> str:
        """Build candidate-specific no-repetition exclusion & competency coverage guidance."""
        lines: List[str] = []
        if excluded_questions:
            recent_sample = excluded_questions[-25:]
            lines.append(
                "NO-REPETITION RULE (MANDATORY): This candidate has ALREADY answered or seen the following "
                "questions for this Job Opening. Do NOT repeat or paraphrase any of them:"
            )
            for idx, q in enumerate(recent_sample, start=1):
                lines.append(f"  {idx}. {q}")
        if uncovered_skills:
            lines.append(
                f"PRIORITIZE UNCOVERED SKILLS/COMPETENCIES FIRST: {', '.join(uncovered_skills[:12])}"
            )
        return "\n".join(lines)

    def _validate_and_normalize_plan(
        self,
        plan: InterviewPlan,
        request: InterviewCreateRequest,
        job_profile: Optional["RichJobProfile"] = None,
        excluded_questions: Optional[List[str]] = None,
    ) -> InterviewPlan:
        """Verify business constraints, no-repetition rules, and normalize question indices and IDs."""
        if not plan.questions:
            raise PlannerError("Generated interview plan contains no questions.")

        from app.services.question_history_service import QuestionHistoryService

        history_checker = QuestionHistoryService(None)
        prior_pool = list(excluded_questions or [])
        seen_in_plan: List[str] = []

        normalized_questions = []
        for idx, q in enumerate(plan.questions):
            q_text = q.question_text.strip()
            if prior_pool:
                is_dup, matched, sim = history_checker.check_duplicate(q_text, prior_pool)
                if is_dup:
                    raise PlannerError(
                        f"Planned question #{idx + 1} repeats or paraphrases a previously asked question "
                        f"(similarity={sim:.2f}, matched='{matched[:80]}'). Generate a fresh, distinct question."
                    )
            if seen_in_plan:
                is_dup_plan, matched_plan, sim_plan = history_checker.check_duplicate(q_text, seen_in_plan)
                if is_dup_plan:
                    raise PlannerError(
                        f"Planned question #{idx + 1} duplicates another question in the same plan "
                        f"(similarity={sim_plan:.2f}, matched='{matched_plan[:80]}')."
                    )
            seen_in_plan.append(q_text)

            q_id = q.question_id if q.question_id and len(q.question_id) > 2 else str(uuid.uuid4())
            normalized_q = PlannedQuestion(
                question_id=q_id,
                question_index=idx,
                question_text=q_text,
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
        target_skills = list(plan.target_skills or [])
        if not target_skills:
            target_skills = list({q.skill for q in normalized_questions})
        if job_profile and job_profile.technical_skills:
            for s in job_profile.technical_skills[:8]:
                if s not in target_skills:
                    target_skills.append(s)

        return InterviewPlan(
            competencies=plan.competencies or (list(job_profile.competencies[:6]) if job_profile else []),
            target_skills=target_skills,
            questions=normalized_questions,
            estimated_duration_minutes=plan.estimated_duration_minutes or (request.interview_duration or len(normalized_questions) * 6),
            summary=plan.summary.strip(),
        )
