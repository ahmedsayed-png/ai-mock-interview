from typing import Any, Dict, List
from app.agents.evaluators.adaptive import (
    AdaptiveInterviewer,
    normalize_difficulty,
    normalize_question_text,
)
from app.agents.evaluators.follow_up_generator import FollowUpGenerator
from app.agents.intent_classifier import IntentClassifier
from app.agents.report_generator import ReportGenerator
from app.agents.tool_executor import AgentToolRegistry, ToolCallRequest
from app.api.schemas.common import CandidateIntent
from app.api.schemas.evaluation import AdaptiveAction, AdaptiveDecision
from app.core.config import settings
from app.core.logging import get_logger
from app.core.observability import build_trace_event
from app.graph.state import InterviewState

logger = get_logger(__name__)


def _append_agent_trace(
    state: InterviewState,
    event_type: str,
    node_name: str,
    agent_obj: Any,
    summary: str = "",
) -> List[Dict[str, Any]]:
    """Append sanitized agent execution trace from agent_obj.last_trace if available."""
    trace = list(state.get("execution_trace") or [])
    t_meta = getattr(agent_obj, "last_trace", None)
    if isinstance(t_meta, dict):
        trace.append(
            build_trace_event(
                event_type=event_type,
                node_or_agent=node_name,
                status=t_meta.get("status", "success"),
                duration_ms=float(t_meta.get("latency_ms", 0.0)),
                attempts=int(t_meta.get("attempts", 1)),
                prompt_tokens=t_meta.get("prompt_tokens"),
                completion_tokens=t_meta.get("completion_tokens"),
                tokens_available=t_meta.get("tokens_available"),
                error_category=t_meta.get("error_category"),
                summary=summary,
                error=t_meta.get("error"),
            )
        )
    return trace[-30:]


def classify_intent_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Classify candidate input into canonical intent using bounded recent context."""
    candidate_answer = state.get("candidate_answer") or ""
    current_q = state.get("current_question") or {}
    language = state.get("language", "English")
    existing_history = list(state.get("conversation_history") or [])
    recent_history = existing_history[-6:]

    classifier = IntentClassifier()
    result = classifier.classify_intent(
        candidate_message=candidate_answer,
        current_question=current_q.get("question_text", ""),
        language=language,
        recent_history=recent_history,
    )

    logger.info(f"Classified candidate message intent: {result.intent.value} ({result.reasoning})")

    # Record candidate's message in conversation history
    conv_history = existing_history
    conv_history.append(
        {
            "role": "candidate",
            "content": candidate_answer,
            "intent": result.intent.value,
            "question_index": state.get("current_question_index", 0),
        }
    )

    return {
        "intent": result.intent.value,
        "conversation_history": conv_history,
        "execution_trace": _append_agent_trace(
            state, "intent_classification", "classify_intent", classifier, summary=f"intent={result.intent.value}"
        ),
    }


def generate_follow_up_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Generate targeted follow-up question when candidate scored below threshold."""
    current_q = state.get("current_question") or {}
    candidate_answer = state.get("candidate_answer") or ""
    target_concept = state.get("follow_up_target") or "technical trade-offs"
    tech_data = state.get("technical_evaluation") or {}
    feedback_summary = tech_data.get("technical_feedback") or "Please elaborate on this aspect."
    job_role = state.get("job_role", "Software Engineer")
    experience_level = state.get("experience_level", "mid")
    language = state.get("language", "English")
    follow_up_count = state.get("follow_up_count", 0) + 1

    prior_asked = list(state.get("asked_question_texts") or [])
    if current_q.get("question_text"):
        prior_asked.append(current_q["question_text"])

    generator = FollowUpGenerator()
    follow_up_question = generator.generate_follow_up(
        question=current_q,
        candidate_answer=candidate_answer,
        target_concept=target_concept,
        feedback_summary=feedback_summary,
        job_role=job_role,
        experience_level=experience_level,
        language=language,
        excluded_questions=prior_asked,
    )

    logger.info(f"Generated follow-up question #{follow_up_count}: '{follow_up_question[:60]}...'")

    updated_asked = list(state.get("asked_question_texts") or [])
    if follow_up_question not in updated_asked:
        updated_asked.append(follow_up_question)

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": follow_up_question,
            "is_follow_up": True,
            "follow_up_count": follow_up_count,
            "question_index": state.get("current_question_index", 0),
        }
    )

    return {
        "follow_up_count": follow_up_count,
        "follow_up_question": follow_up_question,
        "response_message": follow_up_question,
        "conversation_history": conv_history,
        "asked_question_texts": updated_asked,
        "execution_trace": _append_agent_trace(
            state, "follow_up", "generate_follow_up", generator, summary=f"follow_up=#{follow_up_count}"
        ),
    }


def decide_next_step_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Decide next adaptive interview action, difficulty, topic, or tool call."""
    interviewer = AdaptiveInterviewer()
    decision, trajectory = interviewer.decide_next_step(state)
    agent_iterations = int(state.get("agent_iterations", 0)) + 1
    pending_tool = trajectory.get("pending_tool_call")
    trace_meta = trajectory.get("trace_meta") or {}

    trace = list(state.get("execution_trace") or [])
    trace.append(
        build_trace_event(
            event_type="adaptive_decision",
            node_or_agent="decide_next_step",
            status=trace_meta.get("status", "success"),
            duration_ms=float(trace_meta.get("latency_ms", 0.0)),
            attempts=int(trace_meta.get("attempts", 1)),
            prompt_tokens=trace_meta.get("prompt_tokens"),
            completion_tokens=trace_meta.get("completion_tokens"),
            tokens_available=trace_meta.get("tokens_available"),
            error_category=trace_meta.get("error_category"),
            summary=(
                f"tool={pending_tool.get('tool_name')}"
                if pending_tool
                else f"action={decision.action.value} diff={decision.target_difficulty} reason={decision.reasoning}"
            ),
            error=trace_meta.get("fallback_reason"),
        )
    )

    logger.info(
        f"Adaptive decision: action={decision.action.value}, "
        f"target_difficulty={decision.target_difficulty}, "
        f"target_competency={decision.target_competency}, "
        f"pending_tool={pending_tool.get('tool_name') if pending_tool else None}, "
        f"iterations={agent_iterations}"
    )
    return {
        "adaptive_decision": decision.model_dump(mode="json"),
        "current_difficulty": decision.target_difficulty,
        "agent_iterations": agent_iterations,
        "pending_tool_call": pending_tool,
        "execution_trace": trace[-30:],
    }


def execute_tool_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Validate and execute a pending agent tool call safely."""
    pending = state.get("pending_tool_call") or {}
    prior_results = list(state.get("tool_results") or [])
    trace = list(state.get("execution_trace") or [])
    tool_calls_this_turn = int(state.get("tool_calls_this_turn", 0)) + 1

    registry = AgentToolRegistry()
    try:
        req = ToolCallRequest(**pending)
        res = registry.execute(req, prior_results=prior_results)
    except Exception as exc:
        logger.warning(f"Malformed pending_tool_call rejected safely: {exc}")
        res_dict = {
            "tool_name": str(pending.get("tool_name", "unknown")),
            "arguments_hash": "invalid",
            "success": False,
            "output": None,
            "error": str(exc),
            "cached": False,
        }
    else:
        res_dict = res.model_dump(mode="json")

    prior_results.append(res_dict)
    trace.append(
        build_trace_event(
            event_type="tool_call",
            node_or_agent=res_dict["tool_name"],
            status="success" if res_dict["success"] else "error",
            summary=f"cached={res_dict.get('cached', False)}",
            error=res_dict.get("error"),
        )
    )

    return {
        "pending_tool_call": None,
        "tool_results": prior_results[-20:],
        "tool_calls_this_turn": tool_calls_this_turn,
        "execution_trace": trace[-30:],
    }


def proceed_next_question_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Archive answered question and transition using adaptive decision or sequential fallback."""
    current_idx = state.get("current_question_index", 0)
    current_q = state.get("current_question") or {}
    plan = dict(state.get("interview_plan") or {})
    questions = [dict(q) for q in (plan.get("questions") or [])]
    total_q = state.get("number_of_questions") or len(questions)

    # 1. Archive current question result
    tech_data = state.get("technical_evaluation") or {}
    comm_data = state.get("communication_evaluation") or {}

    q_result = {
        "question_id": current_q.get("question_id"),
        "question_index": current_idx,
        "question_text": current_q.get("question_text", ""),
        "skill": current_q.get("skill", ""),
        "difficulty": current_q.get("difficulty", state.get("current_difficulty") or "medium"),
        "candidate_answer": state.get("candidate_answer", ""),
        "technical_score": tech_data.get("score"),
        "communication_score": comm_data.get("score"),
        "average_score": state.get("average_score"),
        "strengths": tech_data.get("strengths", []) + comm_data.get("strengths", []),
        "weaknesses": tech_data.get("weaknesses", []) + comm_data.get("weaknesses", []),
        "follow_up_count": state.get("follow_up_count", 0),
        "status": "answered",
    }

    question_results = list(state.get("question_results") or [])
    existing_idx = next((i for i, r in enumerate(question_results) if r.get("question_index") == current_idx), None)
    if existing_idx is not None:
        question_results[existing_idx] = q_result
    else:
        question_results.append(q_result)

    completed_questions = list(state.get("completed_questions") or [])
    if current_idx not in completed_questions:
        completed_questions.append(current_idx)

    asked_question_texts = list(state.get("asked_question_texts") or [])
    asked_norm = {normalize_question_text(t) for t in asked_question_texts if t}
    if current_q.get("question_text"):
        curr_norm = normalize_question_text(current_q["question_text"])
        if curr_norm not in asked_norm:
            asked_question_texts.append(current_q["question_text"])
            asked_norm.add(curr_norm)

    skipped_questions = list(state.get("skipped_questions") or [])
    done_indices = set(completed_questions) | set(skipped_questions)

    adaptive_raw = state.get("adaptive_decision")
    agent_iterations = int(state.get("agent_iterations", 0))

    # 2. Check completion conditions (budget, adaptive decision, max iterations)
    budget_exhausted = len(done_indices) >= total_q
    iterations_exhausted = agent_iterations >= settings.MAX_AGENT_ITERATIONS and adaptive_raw is not None
    explicit_complete = bool(
        adaptive_raw and adaptive_raw.get("action") == AdaptiveAction.COMPLETE_INTERVIEW.value
    )

    if budget_exhausted or iterations_exhausted or explicit_complete:
        logger.info(
            f"Completing interview (done={len(done_indices)}/{total_q}, "
            f"iterations={agent_iterations}/{settings.MAX_AGENT_ITERATIONS})."
        )
        closing_msg = "Thank you! You have answered all interview questions. Generating your evaluation report..."
        return {
            "question_results": question_results,
            "completed_questions": completed_questions,
            "asked_question_texts": asked_question_texts,
            "interview_status": "completed",
            "response_message": closing_msg,
        }

    # 3. Select or generate the next question
    next_idx: int | None = None
    next_q: Dict[str, Any] | None = None

    if adaptive_raw:
        decision = AdaptiveDecision(**adaptive_raw)
        unused_indices = [
            i for i, q in enumerate(questions)
            if i not in done_indices
            and normalize_question_text(q.get("question_text", "")) not in asked_norm
        ]

        if decision.action == AdaptiveAction.NEXT_EXISTING_QUESTION:
            if (
                decision.target_question_index is not None
                and decision.target_question_index in unused_indices
            ):
                next_idx = decision.target_question_index
                next_q = questions[next_idx]
            elif unused_indices:
                next_idx = unused_indices[0]
                next_q = questions[next_idx]

        elif decision.action in (
            AdaptiveAction.INCREASE_DIFFICULTY,
            AdaptiveAction.DECREASE_DIFFICULTY,
        ):
            target_diff = normalize_difficulty(
                decision.target_difficulty, state.get("experience_level", "mid")
            )
            target_comp = (decision.target_competency or "").strip().lower()
            matching_idx = next(
                (
                    i for i in unused_indices
                    if normalize_difficulty(questions[i].get("difficulty"), state.get("experience_level", "mid")) == target_diff
                    and target_comp
                    and (questions[i].get("skill") or "").strip().lower() == target_comp
                ),
                None,
            ) or next(
                (
                    i for i in unused_indices
                    if normalize_difficulty(questions[i].get("difficulty"), state.get("experience_level", "mid")) == target_diff
                ),
                None,
            )
            if matching_idx is not None:
                next_idx = matching_idx
                next_q = questions[next_idx]

        # Generate adaptive question when requested or when no suitable unused planned question matched
        if next_q is None:
            slot_candidates = [i for i in range(len(questions)) if i not in done_indices]
            next_idx = slot_candidates[0] if slot_candidates else len(questions)
            existing_id = questions[next_idx].get("question_id") if next_idx < len(questions) else None
            next_q = AdaptiveInterviewer().generate_adaptive_question(
                state=state,
                decision=decision,
                slot_index=next_idx,
                existing_question_id=existing_id,
                asked_texts=asked_question_texts,
            )
            if next_idx < len(questions):
                questions[next_idx] = next_q
            else:
                questions.append(next_q)
            plan["questions"] = questions
    else:
        # Backward-compatible sequential fallback if called without decide_next_step_node
        seq_idx = current_idx + 1
        if seq_idx < total_q and seq_idx < len(questions):
            next_idx = seq_idx
            next_q = questions[seq_idx]

    if next_q is not None and next_idx is not None:
        if next_q.get("question_text"):
            nxt_norm = normalize_question_text(next_q["question_text"])
            if nxt_norm not in asked_norm:
                asked_question_texts.append(next_q["question_text"])

        step_num = len(done_indices) + 1
        transition_msg = (
            f"Thank you. Let's move to question {step_num} of {total_q}:\n\n"
            f"{next_q.get('question_text')}"
        )

        conv_history = list(state.get("conversation_history") or [])
        conv_history.append(
            {
                "role": "interviewer",
                "content": transition_msg,
                "question_index": next_idx,
                "question_id": next_q.get("question_id"),
            }
        )

        logger.info(
            f"Advanced to question slot {next_idx} ({step_num}/{total_q}, "
            f"difficulty={next_q.get('difficulty')}, skill={next_q.get('skill')})"
        )

        return {
            "interview_plan": plan,
            "current_question_index": next_idx,
            "current_question": next_q,
            "current_difficulty": normalize_difficulty(
                next_q.get("difficulty"), state.get("experience_level", "mid")
            ),
            "asked_question_texts": asked_question_texts,
            "follow_up_count": 0,
            "follow_up_target": None,
            "tool_calls_this_turn": 0,
            "pending_tool_call": None,
            "question_results": question_results,
            "completed_questions": completed_questions,
            "response_message": transition_msg,
            "conversation_history": conv_history,
            "interview_status": "in_progress",
        }

    # Fallback completion if no questions remain
    logger.info(f"Completed all {total_q} questions. Transitioning to completion.")
    closing_msg = "Thank you! You have answered all interview questions. Generating your evaluation report..."
    return {
        "question_results": question_results,
        "completed_questions": completed_questions,
        "asked_question_texts": asked_question_texts,
        "interview_status": "completed",
        "response_message": closing_msg,
    }


def handle_hint_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Deliver encouraging hint while keeping current question active."""
    current_q = state.get("current_question") or {}
    candidate_msg = state.get("candidate_answer") or ""
    language = state.get("language", "English")

    generator = FollowUpGenerator()
    hint_text = generator.generate_hint(
        question=current_q,
        candidate_message=candidate_msg,
        language=language,
    )

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": f"[Hint]: {hint_text}",
            "question_index": state.get("current_question_index", 0),
        }
    )

    return {
        "response_message": hint_text,
        "conversation_history": conv_history,
        "execution_trace": _append_agent_trace(state, "hint", "handle_hint", generator),
    }


def handle_repeat_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Repeat the current active question without advancing or penalizing."""
    current_q = state.get("current_question") or {}
    current_idx = state.get("current_question_index", 0)
    total_q = state.get("number_of_questions", 0)
    question_text = current_q.get("question_text", "No active question available.")
    repeat_msg = f"Sure, here is question {current_idx + 1} of {total_q} again:\n\n{question_text}"

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": repeat_msg,
            "question_index": current_idx,
            "question_id": current_q.get("question_id"),
        }
    )

    return {
        "response_message": repeat_msg,
        "conversation_history": conv_history,
    }


def handle_clarification_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Request clarification without advancing the question."""
    current_q = state.get("current_question") or {}
    candidate_msg = state.get("candidate_answer") or ""
    language = state.get("language", "English")

    generator = FollowUpGenerator()
    clarification_text = generator.generate_clarification(
        question=current_q,
        candidate_message=candidate_msg,
        language=language,
    )

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": clarification_text,
            "question_index": state.get("current_question_index", 0),
        }
    )

    return {
        "response_message": clarification_text,
        "conversation_history": conv_history,
        "execution_trace": _append_agent_trace(state, "clarification", "handle_clarification", generator),
    }


def handle_skip_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Mark current question as skipped and advance to next."""
    current_idx = state.get("current_question_index", 0)
    current_q = state.get("current_question") or {}
    plan = state.get("interview_plan") or {}
    questions = plan.get("questions", [])
    total_q = len(questions) if questions else state.get("number_of_questions", 0)

    # 1. Record skip and track asked questions
    skipped_questions = list(state.get("skipped_questions") or [])
    if current_idx not in skipped_questions:
        skipped_questions.append(current_idx)

    asked_question_texts = list(state.get("asked_question_texts") or [])
    asked_norm = {normalize_question_text(t) for t in asked_question_texts if t}
    if current_q.get("question_text"):
        curr_norm = normalize_question_text(current_q["question_text"])
        if curr_norm not in asked_norm:
            asked_question_texts.append(current_q["question_text"])
            asked_norm.add(curr_norm)

    skip_result = {
        "question_id": current_q.get("question_id"),
        "question_index": current_idx,
        "question_text": current_q.get("question_text", ""),
        "skill": current_q.get("skill", ""),
        "difficulty": current_q.get("difficulty", "medium"),
        "candidate_answer": "[SKIPPED]",
        "technical_score": 0.0,
        "communication_score": 0.0,
        "average_score": 0.0,
        "strengths": [],
        "weaknesses": ["Candidate chose to skip this question"],
        "follow_up_count": 0,
        "status": "skipped",
    }

    question_results = list(state.get("question_results") or [])
    existing_idx = next((i for i, r in enumerate(question_results) if r.get("question_index") == current_idx), None)
    if existing_idx is not None:
        question_results[existing_idx] = skip_result
    else:
        question_results.append(skip_result)

    completed_questions = list(state.get("completed_questions") or [])
    done_indices = set(completed_questions) | set(skipped_questions)

    unused_indices = [
        i for i, q in enumerate(questions)
        if i not in done_indices
        and normalize_question_text(q.get("question_text", "")) not in asked_norm
    ]

    next_idx = None
    if len(done_indices) < total_q and unused_indices:
        seq_candidate = current_idx + 1
        next_idx = seq_candidate if seq_candidate in unused_indices else unused_indices[0]

    # 2. Advance to next question or end
    if next_idx is not None:
        next_q = questions[next_idx]
        if next_q.get("question_text"):
            nxt_norm = normalize_question_text(next_q["question_text"])
            if nxt_norm not in asked_norm:
                asked_question_texts.append(next_q["question_text"])

        step_num = len(done_indices) + 1
        skip_msg = (
            f"Understood, skipping this question. Let's move to question {step_num} of {total_q}:\n\n"
            f"{next_q.get('question_text')}"
        )
        conv_history = list(state.get("conversation_history") or [])
        conv_history.append(
            {
                "role": "interviewer",
                "content": skip_msg,
                "question_index": next_idx,
                "question_id": next_q.get("question_id"),
            }
        )

        return {
            "current_question_index": next_idx,
            "current_question": next_q,
            "current_difficulty": normalize_difficulty(
                next_q.get("difficulty"), state.get("experience_level", "mid")
            ),
            "asked_question_texts": asked_question_texts,
            "follow_up_count": 0,
            "follow_up_target": None,
            "skipped_questions": skipped_questions,
            "question_results": question_results,
            "response_message": skip_msg,
            "conversation_history": conv_history,
            "interview_status": "in_progress",
        }

    # All questions finished
    closing_msg = "Question skipped. You have reached the end of the interview! Generating your evaluation report..."
    return {
        "skipped_questions": skipped_questions,
        "asked_question_texts": asked_question_texts,
        "question_results": question_results,
        "interview_status": "completed",
        "response_message": closing_msg,
    }


def handle_end_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Gracefully handle candidate requested early termination."""
    logger.info("Candidate requested early termination of the interview.")
    return {
        "interview_status": "completed",
        "response_message": "Interview terminated upon candidate request. Preparing your final evaluation report...",
    }


def generate_final_report_node(state: InterviewState) -> Dict[str, Any]:
    """Graph node: Synthesize comprehensive final report from ground-truth recorded data."""
    generator = ReportGenerator()
    report = generator.generate_report(
        candidate_name=state.get("candidate_name", "Candidate"),
        job_role=state.get("job_role", "Software Engineer"),
        experience_level=state.get("experience_level", "mid"),
        interview_type=state.get("interview_type", "mixed"),
        total_questions=state.get("number_of_questions", 0),
        question_results=state.get("question_results", []),
        skipped_questions=state.get("skipped_questions", []),
    )

    summary_msg = (
        f"Thank you for completing the interview!\n\n"
        f"### Performance Summary\n"
        f"- **Overall Score**: {report.overall_score}/10.0\n"
        f"- **Technical Score**: {report.technical_score}/10.0\n"
        f"- **Communication Score**: {report.communication_score}/10.0\n\n"
        f"**Summary**: {report.summary}\n\n"
        f"Your detailed report and personalized learning plan have been saved."
    )

    conv_history = list(state.get("conversation_history") or [])
    conv_history.append(
        {
            "role": "interviewer",
            "content": summary_msg,
            "final_report": True,
        }
    )

    return {
        "interview_status": "completed",
        "final_report": report.model_dump(),
        "response_message": summary_msg,
        "conversation_history": conv_history,
        "execution_trace": _append_agent_trace(
            state, "final_report", "generate_final_report", generator, summary=f"overall={report.overall_score}"
        ),
    }
