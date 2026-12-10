"""Adaptive interview decision-making and dynamic question generation."""

import uuid
from typing import Any, Dict, List, Optional, Tuple
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.tool_executor import MAX_TOOL_CALLS_PER_TURN, AgentToolRegistry, ToolCallRequest
from app.api.schemas.evaluation import (
    AdaptiveAction,
    AdaptiveDecision,
    AdaptiveQuestionPayload,
    DifficultyDirection,
)
from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import (
    CircuitBreakerOpenError,
    QuotaExhaustedError,
    classify_error_category,
    get_routed_chat_model,
    invoke_structured_llm,
)
from app.prompts.adaptive import (
    ADAPTIVE_DECISION_SYSTEM_PROMPT,
    ADAPTIVE_DECISION_USER_PROMPT,
    ADAPTIVE_QUESTION_SYSTEM_PROMPT,
    ADAPTIVE_QUESTION_USER_PROMPT,
)

logger = get_logger(__name__)

DIFFICULTY_LEVELS: Tuple[str, ...] = ("easy", "medium", "hard", "advanced")


def normalize_difficulty(difficulty: Optional[str], experience_level: str = "mid") -> str:
    """Normalize difficulty string into one of easy, medium, hard, advanced."""
    if difficulty:
        norm = difficulty.strip().lower()
        if norm in DIFFICULTY_LEVELS:
            return norm
        if norm in ("beginner", "junior", "basic"):
            return "easy"
        if norm in ("intermediate", "mid"):
            return "medium"
        if norm in ("senior", "expert"):
            return "hard"

    exp = (experience_level or "mid").strip().lower()
    if exp in ("junior", "entry"):
        return "easy"
    if exp in ("senior",):
        return "hard"
    if exp in ("lead", "staff", "principal"):
        return "advanced"
    return "medium"


def step_difficulty(current: str, delta: int) -> str:
    """Move difficulty by at most delta (-1, 0, +1) within DIFFICULTY_LEVELS."""
    curr = normalize_difficulty(current)
    idx = DIFFICULTY_LEVELS.index(curr)
    clamped_delta = max(-1, min(1, delta))
    new_idx = max(0, min(len(DIFFICULTY_LEVELS) - 1, idx + clamped_delta))
    return DIFFICULTY_LEVELS[new_idx]


def normalize_question_text(text: str) -> str:
    """Canonicalize question text for duplicate detection."""
    return " ".join((text or "").strip().lower().split())


class AdaptiveInterviewer:
    """Agent component that adapts difficulty, topic selection, and question generation."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> BaseChatModel:
        if self._custom_llm is not None:
            return self._custom_llm
        return get_routed_chat_model(
            agent_name="AdaptiveInterviewer",
            temperature=0.2,
            requires_structured_output=True,
        )

    def analyze_trajectory(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Compute multi-turn performance signals, competency coverage, and budget."""
        plan = state.get("interview_plan") or {}
        questions = plan.get("questions") or []
        total_q = state.get("number_of_questions") or len(questions) or 1
        current_idx = state.get("current_question_index", 0)
        current_q = state.get("current_question") or {}

        completed = list(state.get("completed_questions") or [])
        skipped = list(state.get("skipped_questions") or [])
        done_indices = set(completed) | set(skipped)
        if current_q and state.get("average_score") is not None:
            done_indices.add(current_idx)

        remaining_budget = max(0, total_q - len(done_indices))

        # Build effective results list including the just-evaluated turn if not yet archived
        results = list(state.get("question_results") or [])
        if (
            current_q
            and state.get("average_score") is not None
            and not any(r.get("question_index") == current_idx for r in results)
        ):
            tech_eval = state.get("technical_evaluation") or {}
            comm_eval = state.get("communication_evaluation") or {}
            results.append(
                {
                    "question_index": current_idx,
                    "question_text": current_q.get("question_text", ""),
                    "skill": current_q.get("skill", ""),
                    "difficulty": current_q.get("difficulty", state.get("current_difficulty") or "medium"),
                    "technical_score": tech_eval.get("score"),
                    "communication_score": comm_eval.get("score"),
                    "average_score": state.get("average_score"),
                    "weaknesses": tech_eval.get("weaknesses", []),
                    "missing_concepts": tech_eval.get("missing_concepts", []),
                }
            )

        tech_scores: List[float] = [
            float(r["technical_score"])
            for r in results
            if r.get("technical_score") is not None
        ]
        avg_scores: List[float] = [
            float(r["average_score"])
            for r in results
            if r.get("average_score") is not None
        ]

        # Multi-turn trend calculation
        trend = "stable"
        if len(tech_scores) >= 2:
            split = len(tech_scores) // 2
            earlier_avg = sum(tech_scores[:split]) / max(1, len(tech_scores[:split]))
            recent_avg = sum(tech_scores[split:]) / max(1, len(tech_scores[split:]))
            if recent_avg - earlier_avg >= 1.0:
                trend = "improving"
            elif earlier_avg - recent_avg >= 1.0:
                trend = "declining"

        demonstrated_competencies: List[str] = []
        weak_skill_counts: Dict[str, int] = {}
        covered_skills: set[str] = set()

        for r in results:
            skill = (r.get("skill") or "").strip()
            t_score = r.get("technical_score")
            if skill:
                covered_skills.add(skill)
                if t_score is not None and float(t_score) >= 7.5:
                    if skill not in demonstrated_competencies:
                        demonstrated_competencies.append(skill)
                elif t_score is not None and float(t_score) < 6.0:
                    weak_skill_counts[skill] = weak_skill_counts.get(skill, 0) + 1

        repeated_weaknesses: List[str] = [
            skill for skill, count in weak_skill_counts.items() if count >= 2
        ]
        # Also include single weak skills if no multi-count weaknesses yet, for targeted recovery
        single_weak_skills = [
            skill for skill, count in weak_skill_counts.items() if count == 1
        ]

        target_skills = list(plan.get("target_skills") or [])
        uncovered_skills = [s for s in target_skills if s not in covered_skills]

        asked_texts = list(state.get("asked_question_texts") or [])
        if current_q.get("question_text"):
            asked_texts.append(current_q["question_text"])
        # Include previously asked questions from cross-session cognitive memory
        memory = state.get("candidate_memory") or {}
        for prev_q in memory.get("previously_asked_questions") or []:
            if prev_q and prev_q not in asked_texts:
                asked_texts.append(prev_q)
        for mem_weak in memory.get("repeated_weaknesses") or []:
            if mem_weak and mem_weak not in repeated_weaknesses and mem_weak not in demonstrated_competencies:
                repeated_weaknesses.append(mem_weak)
        asked_norm = {normalize_question_text(t) for t in asked_texts if t}

        unused_planned: List[Dict[str, Any]] = []
        for idx, q in enumerate(questions):
            if idx in done_indices:
                continue
            q_text = q.get("question_text", "")
            if normalize_question_text(q_text) in asked_norm:
                continue
            unused_planned.append(
                {
                    "question_index": idx,
                    "skill": q.get("skill", "General"),
                    "difficulty": normalize_difficulty(
                        q.get("difficulty"), state.get("experience_level", "mid")
                    ),
                    "question_text": q_text,
                }
            )

        current_diff = normalize_difficulty(
            state.get("current_difficulty") or current_q.get("difficulty"),
            state.get("experience_level", "mid"),
        )

        return {
            "total_questions": total_q,
            "completed_count": len(done_indices),
            "skipped_count": len(skipped),
            "remaining_budget": remaining_budget,
            "recent_technical_scores": tech_scores[-5:],
            "recent_average_scores": avg_scores[-5:],
            "performance_trend": trend,
            "demonstrated_competencies": demonstrated_competencies,
            "repeated_weaknesses": repeated_weaknesses,
            "weak_skills": repeated_weaknesses or single_weak_skills,
            "uncovered_skills": uncovered_skills,
            "unused_planned_questions": unused_planned,
            "asked_norm": asked_norm,
            "asked_texts": asked_texts,
            "current_difficulty": current_diff,
            "competencies": plan.get("competencies") or [],
        }

    def _deterministic_decision(self, trajectory: Dict[str, Any]) -> AdaptiveDecision:
        """Rule-based multi-signal fallback when LLM is unavailable or fails."""
        tech_scores: List[float] = trajectory["recent_technical_scores"]
        trend: str = trajectory["performance_trend"]
        current_diff: str = trajectory["current_difficulty"]
        repeated_weak: List[str] = trajectory["repeated_weaknesses"]
        weak_skills: List[str] = trajectory["weak_skills"]
        uncovered: List[str] = trajectory["uncovered_skills"]
        unused: List[Dict[str, Any]] = trajectory["unused_planned_questions"]

        recent_window = tech_scores[-3:] if tech_scores else []
        mean_tech = sum(recent_window) / len(recent_window) if recent_window else 6.0

        # Multi-turn strong performance -> increase difficulty (never from a single isolated score if history shows struggle)
        if len(recent_window) >= 2 and mean_tech >= 7.5 and trend != "declining" and current_diff != "advanced":
            target_diff = step_difficulty(current_diff, +1)
            target_comp = uncovered[0] if uncovered else (unused[0]["skill"] if unused else "System Design")
            return AdaptiveDecision(
                action=AdaptiveAction.INCREASE_DIFFICULTY,
                difficulty_direction=DifficultyDirection.INCREASE,
                target_difficulty=target_diff,
                target_competency=target_comp,
                reasoning=(
                    f"Sustained strong technical performance (recent avg {mean_tech:.1f}, trend={trend}). "
                    f"Stepping difficulty from {current_diff} to {target_diff}."
                ),
            )

        # Repeated weakness -> revisit weak topic
        if repeated_weak:
            target_diff = step_difficulty(current_diff, -1) if mean_tech < 5.5 else current_diff
            direction = (
                DifficultyDirection.DECREASE
                if target_diff != current_diff
                else DifficultyDirection.MAINTAIN
            )
            return AdaptiveDecision(
                action=AdaptiveAction.REVISIT_WEAK_TOPIC,
                difficulty_direction=direction,
                target_difficulty=target_diff,
                target_competency=repeated_weak[0],
                reasoning=(
                    f"Repeated weakness detected in '{repeated_weak[0]}'. "
                    f"Generating targeted follow-up topic question at {target_diff} difficulty."
                ),
            )

        # Multi-turn weak performance -> decrease difficulty
        if len(recent_window) >= 2 and mean_tech < 5.5 and trend != "improving" and current_diff != "easy":
            target_diff = step_difficulty(current_diff, -1)
            target_comp = weak_skills[0] if weak_skills else (uncovered[0] if uncovered else "Core Fundamentals")
            return AdaptiveDecision(
                action=AdaptiveAction.DECREASE_DIFFICULTY,
                difficulty_direction=DifficultyDirection.DECREASE,
                target_difficulty=target_diff,
                target_competency=target_comp,
                reasoning=(
                    f"Consistent technical difficulty (recent avg {mean_tech:.1f}, trend={trend}). "
                    f"Stepping difficulty down from {current_diff} to {target_diff}."
                ),
            )

        # Select matching unused planned question if available
        if unused:
            preferred = next(
                (q for q in unused if q["skill"] in uncovered and q["difficulty"] == current_diff),
                None,
            ) or next(
                (q for q in unused if q["difficulty"] == current_diff),
                None,
            ) or next(
                (q for q in unused if q["skill"] in uncovered),
                None,
            ) or unused[0]
            return AdaptiveDecision(
                action=AdaptiveAction.NEXT_EXISTING_QUESTION,
                difficulty_direction=DifficultyDirection.MAINTAIN,
                target_difficulty=preferred["difficulty"],
                target_competency=preferred["skill"],
                target_question_index=preferred["question_index"],
                reasoning=f"Continuing with planned question {preferred['question_index']} on '{preferred['skill']}'.",
            )

        # Otherwise generate adaptive question for uncovered competency
        target_comp = uncovered[0] if uncovered else "Problem Solving"
        return AdaptiveDecision(
            action=AdaptiveAction.GENERATE_ADAPTIVE_QUESTION,
            difficulty_direction=DifficultyDirection.MAINTAIN,
            target_difficulty=current_diff,
            target_competency=target_comp,
            reasoning=f"Generating adaptive question for uncovered competency '{target_comp}'.",
        )

    def _apply_guardrails(
        self,
        decision: AdaptiveDecision,
        trajectory: Dict[str, Any],
        agent_iterations: int,
        max_iterations: int,
    ) -> AdaptiveDecision:
        """Enforce deterministic safety limits on LLM/fallback adaptive decisions."""
        remaining_budget = trajectory["remaining_budget"]
        current_diff = trajectory["current_difficulty"]
        unused = trajectory["unused_planned_questions"]

        # Hard limit 1: Question budget exhausted
        if remaining_budget <= 0:
            return AdaptiveDecision(
                action=AdaptiveAction.COMPLETE_INTERVIEW,
                difficulty_direction=DifficultyDirection.MAINTAIN,
                target_difficulty=current_diff,
                reasoning="Question budget exhausted; completing interview.",
            )

        # Hard limit 2: Max graph iterations reached
        if agent_iterations >= max_iterations:
            return AdaptiveDecision(
                action=AdaptiveAction.COMPLETE_INTERVIEW,
                difficulty_direction=DifficultyDirection.MAINTAIN,
                target_difficulty=current_diff,
                reasoning=f"Maximum agent iteration limit ({max_iterations}) reached; completing interview.",
            )

        action = decision.action
        # Prevent premature completion while budget remains
        if action == AdaptiveAction.COMPLETE_INTERVIEW:
            if unused:
                action = AdaptiveAction.NEXT_EXISTING_QUESTION
                decision.target_question_index = unused[0]["question_index"]
            else:
                action = AdaptiveAction.GENERATE_ADAPTIVE_QUESTION

        # Enforce single-step difficulty transitions
        if action == AdaptiveAction.INCREASE_DIFFICULTY:
            target_diff = step_difficulty(current_diff, +1)
            direction = (
                DifficultyDirection.INCREASE
                if target_diff != current_diff
                else DifficultyDirection.MAINTAIN
            )
        elif action == AdaptiveAction.DECREASE_DIFFICULTY:
            target_diff = step_difficulty(current_diff, -1)
            direction = (
                DifficultyDirection.DECREASE
                if target_diff != current_diff
                else DifficultyDirection.MAINTAIN
            )
        else:
            req_diff = normalize_difficulty(decision.target_difficulty)
            curr_idx = DIFFICULTY_LEVELS.index(current_diff)
            req_idx = DIFFICULTY_LEVELS.index(req_diff)
            target_diff = step_difficulty(current_diff, req_idx - curr_idx)
            direction = decision.difficulty_direction

        # Validate target_question_index if NEXT_EXISTING_QUESTION
        target_q_idx = decision.target_question_index
        if action == AdaptiveAction.NEXT_EXISTING_QUESTION:
            valid_indices = {q["question_index"] for q in unused}
            if target_q_idx not in valid_indices:
                if unused:
                    target_q_idx = unused[0]["question_index"]
                else:
                    action = AdaptiveAction.GENERATE_ADAPTIVE_QUESTION
                    target_q_idx = None

        return AdaptiveDecision(
            action=action,
            difficulty_direction=direction,
            target_difficulty=target_diff,
            target_competency=decision.target_competency,
            target_question_index=target_q_idx,
            reasoning=decision.reasoning or "Validated adaptive decision.",
        )

    def decide_next_step(self, state: Dict[str, Any]) -> Tuple[AdaptiveDecision, Dict[str, Any]]:
        """Produce a validated AdaptiveDecision using LLM reasoning + deterministic guardrails."""
        trajectory = self.analyze_trajectory(state)
        agent_iterations = int(state.get("agent_iterations", 0)) + 1
        max_iterations = settings.MAX_AGENT_ITERATIONS

        # Short-circuit without wasting an LLM call if hard limits already require completion
        if trajectory["remaining_budget"] <= 0 or agent_iterations >= max_iterations:
            guarded = self._apply_guardrails(
                AdaptiveDecision(action=AdaptiveAction.COMPLETE_INTERVIEW),
                trajectory,
                agent_iterations,
                max_iterations,
            )
            return guarded, trajectory

        competencies_str = "\n".join(
            f"- {c.get('name')}: {c.get('description', '')}"
            for c in trajectory["competencies"]
        ) or "- Core role competencies"

        unused_str = "\n".join(
            f"- index={q['question_index']}, skill={q['skill']}, difficulty={q['difficulty']}: {q['question_text'][:120]}"
            for q in trajectory["unused_planned_questions"]
        ) or "- None remaining"

        user_prompt = ADAPTIVE_DECISION_USER_PROMPT.format(
            job_role=state.get("job_role", "Software Engineer"),
            experience_level=state.get("experience_level", "mid"),
            interview_type=state.get("interview_type", "technical"),
            language=state.get("language", "English"),
            current_difficulty=trajectory["current_difficulty"],
            remaining_budget=trajectory["remaining_budget"],
            completed_count=trajectory["completed_count"],
            skipped_count=trajectory["skipped_count"],
            total_questions=trajectory["total_questions"],
            recent_technical_scores=trajectory["recent_technical_scores"],
            recent_average_scores=trajectory["recent_average_scores"],
            performance_trend=trajectory["performance_trend"],
            demonstrated_competencies=trajectory["demonstrated_competencies"] or ["None yet"],
            repeated_weaknesses=trajectory["weak_skills"] or ["None"],
            competencies_summary=competencies_str,
            uncovered_skills=trajectory["uncovered_skills"] or ["All target skills covered"],
            unused_planned_questions=unused_str,
        )

        raw_decision: Optional[AdaptiveDecision] = None
        trace_meta: Dict[str, Any] = {
            "status": "fallback",
            "attempts": 0,
            "latency_ms": 0.0,
            "prompt_tokens": None,
            "completion_tokens": None,
            "tokens_available": False,
            "error_category": None,
            "fallback_reason": None,
        }
        try:
            llm = self._get_llm()
            raw_decision, trace_meta = invoke_structured_llm(
                llm,
                AdaptiveDecision,
                [
                    SystemMessage(content=ADAPTIVE_DECISION_SYSTEM_PROMPT),
                    HumanMessage(content=user_prompt),
                ],
                agent_name="AdaptiveInterviewer.decide_next_step",
            )
        except Exception as exc:
            err_cat = classify_error_category(exc)
            logger.warning(f"AdaptiveInterviewer fallback ({err_cat}): {exc}")
            trace_meta["status"] = err_cat
            trace_meta["error_category"] = err_cat
            trace_meta["fallback_reason"] = str(exc)[:180]

        if raw_decision is None:
            raw_decision = self._deterministic_decision(trajectory)

        # Agentic tool selection: allow LLM or trajectory rules to request a validated tool before finalizing
        tool_calls_this_turn = int(state.get("tool_calls_this_turn", 0))
        prior_tool_results = list(state.get("tool_results") or [])
        pending_tool_call: Optional[Dict[str, Any]] = None

        if tool_calls_this_turn < MAX_TOOL_CALLS_PER_TURN:
            if raw_decision.requested_tool:
                req = ToolCallRequest(
                    tool_name=raw_decision.requested_tool,
                    arguments=raw_decision.requested_tool_args or {},
                    reason=raw_decision.reasoning or "LLM requested tool",
                )
                req_hash = AgentToolRegistry.hash_call(req.tool_name, req.arguments)
                if not any(r.get("arguments_hash") == req_hash and r.get("success") for r in prior_tool_results):
                    pending_tool_call = req.model_dump()
            elif len(trajectory["recent_technical_scores"]) >= 2:
                stats_args = {
                    "technical_scores": trajectory["recent_technical_scores"],
                    "communication_scores": trajectory["recent_average_scores"],
                    "total_planned_questions": trajectory["total_questions"],
                    "skipped_count": trajectory["skipped_count"],
                }
                req = ToolCallRequest(
                    tool_name="calculate_interview_statistics",
                    arguments=stats_args,
                    reason="Compute multi-turn statistical summary before adaptive transition",
                )
                req_hash = AgentToolRegistry.hash_call(req.tool_name, req.arguments)
                if not any(r.get("arguments_hash") == req_hash and r.get("success") for r in prior_tool_results):
                    pending_tool_call = req.model_dump()

        trajectory["pending_tool_call"] = pending_tool_call
        trajectory["trace_meta"] = trace_meta
        guarded = self._apply_guardrails(raw_decision, trajectory, agent_iterations, max_iterations)
        return guarded, trajectory

    def generate_adaptive_question(
        self,
        state: Dict[str, Any],
        decision: AdaptiveDecision,
        slot_index: int,
        existing_question_id: Optional[str] = None,
        asked_texts: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Generate a non-duplicate, rubric-backed adaptive question for slot_index."""
        asked_list = list(asked_texts or state.get("asked_question_texts") or [])
        asked_norm = {normalize_question_text(t) for t in asked_list if t}

        target_competency = decision.target_competency or "Core Problem Solving"
        target_difficulty = normalize_difficulty(
            decision.target_difficulty, state.get("experience_level", "mid")
        )
        job_role = state.get("job_role", "Software Engineer")
        experience_level = state.get("experience_level", "mid")
        interview_type = state.get("interview_type", "technical")
        language = state.get("language", "English")

        from app.services.question_history_service import QuestionHistoryService

        history_checker = QuestionHistoryService(None)
        asked_str = "\n".join(f"- {q}" for q in asked_list[-15:]) or "- None"
        user_prompt = ADAPTIVE_QUESTION_USER_PROMPT.format(
            job_role=job_role,
            experience_level=experience_level,
            interview_type=interview_type,
            language=language,
            action=decision.action.value,
            target_competency=target_competency,
            target_difficulty=target_difficulty,
            weaknesses_context=decision.reasoning or "Assess competency depth accurately.",
            asked_questions=asked_str,
        )

        payload: Optional[AdaptiveQuestionPayload] = None
        messages = [
            SystemMessage(content=ADAPTIVE_QUESTION_SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]
        try:
            llm = self._get_llm()
            for attempt in range(3):
                candidate_payload, _ = invoke_structured_llm(
                    llm,
                    AdaptiveQuestionPayload,
                    messages,
                    agent_name="AdaptiveInterviewer.generate_adaptive_question",
                )
                is_dup, matched, sim = history_checker.check_duplicate(
                    candidate_payload.question_text, asked_list
                )
                if not is_dup and normalize_question_text(candidate_payload.question_text) not in asked_norm:
                    payload = candidate_payload
                    break
                logger.warning(
                    f"Adaptive question attempt {attempt + 1} duplicated prior question "
                    f"(sim={sim:.2f}, matched='{str(matched)[:60]}'). Retrying with exclusion."
                )
                messages.append(
                    HumanMessage(
                        content=(
                            f"Your previous question ('{candidate_payload.question_text[:100]}') was too similar "
                            f"to an already-asked question. Generate a completely new question covering a different "
                            f"sub-topic or scenario for {target_competency}."
                        )
                    )
                )
        except QuotaExhaustedError as exc:
            logger.warning(f"Adaptive question generation quota exhausted (no retry); using fallback: {exc}")
        except Exception as exc:
            logger.warning(f"Adaptive question generation failed; using deterministic fallback: {exc}")

        if payload is None:
            fallback_angles = [
                f"architectural design and scalability for {target_competency}",
                f"production debugging and failure recovery in {target_competency}",
                f"data modeling, consistency, and performance tuning for {target_competency}",
                f"security, observability, and automated testing in {target_competency}",
            ]
            fallback_text = None
            for idx_angle, angle in enumerate(fallback_angles):
                candidate_fb = (
                    f"[{target_difficulty.capitalize()}] For a {job_role} ({experience_level}), "
                    f"walk through {angle} (scenario #{slot_index + 1 + idx_angle})."
                )
                is_dup, _, _ = history_checker.check_duplicate(candidate_fb, asked_list)
                if not is_dup and normalize_question_text(candidate_fb) not in asked_norm:
                    fallback_text = candidate_fb
                    break
            if fallback_text is None:
                raise RuntimeError(
                    f"Question bank exhausted: unable to produce a non-repeating adaptive question for '{target_competency}'."
                )
            payload = AdaptiveQuestionPayload(
                question_text=fallback_text,
                skill=target_competency,
                difficulty=target_difficulty,
                question_type=interview_type if interview_type in ("technical", "behavioral") else "technical",
                expected_answer_elements=[
                    f"Core principles of {target_competency}",
                    "Concrete trade-offs and edge-case handling",
                    "Testing and validation strategy",
                ],
                evaluation_criteria=[
                    "Technical accuracy and depth",
                    "Clear reasoning on trade-offs",
                    "Practical applicability to the role",
                ],
            )

        return {
            "question_id": existing_question_id or str(uuid.uuid4()),
            "question_index": slot_index,
            "question_text": payload.question_text,
            "skill": payload.skill,
            "difficulty": normalize_difficulty(payload.difficulty, experience_level),
            "question_type": payload.question_type,
            "expected_answer_elements": payload.expected_answer_elements,
            "evaluation_criteria": payload.evaluation_criteria,
        }
