import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Literal, Optional
from langgraph.graph import END, START, StateGraph
from app.core.logging import get_logger
from app.graph.nodes.evaluation import (
    evaluate_communication_node,
    evaluate_technical_node,
    merge_evaluations_node,
    score_optimizer_node,
)
from app.graph.nodes.execution import (
    classify_intent_node,
    decide_next_step_node,
    execute_tool_node,
    generate_final_report_node,
    generate_follow_up_node,
    handle_clarification_node,
    handle_end_node,
    handle_hint_node,
    handle_repeat_node,
    handle_skip_node,
    proceed_next_question_node,
)
from app.graph.nodes.initialize import (
    initialize_session_node,
    load_interview_plan_node,
    select_first_question_node,
)
from app.graph.routing.routing import (
    route_by_adaptive_decision,
    route_by_intent,
    route_by_interview_completion,
    route_by_optimizer_decision,
)
from app.graph.state import InterviewState

logger = get_logger(__name__)


def dispatch_answer_node(state: InterviewState) -> Dict[str, Any]:
    """Parallel fan-out dispatch node for technical and communication evaluators."""
    return {}


_NODE_AGENT_MAP: Dict[str, str] = {
    "initialize_session": "InterviewOrchestrator",
    "load_interview_plan": "InterviewPlanner",
    "select_first_question": "InterviewPlanner",
    "classify_intent": "IntentClassifier",
    "dispatch_answer": "EvaluationDispatcher",
    "evaluate_technical": "TechnicalEvaluator",
    "evaluate_communication": "CommunicationEvaluator",
    "merge_evaluations": "EvaluationMerger",
    "score_optimizer": "ScoreOptimizer",
    "generate_follow_up": "FollowUpGenerator",
    "decide_next_step": "AdaptiveInterviewer",
    "execute_tool": "ToolExecutor",
    "proceed_next_question": "AdaptiveInterviewer",
    "handle_hint": "FollowUpGenerator",
    "handle_repeat": "InterviewOrchestrator",
    "handle_clarification": "FollowUpGenerator",
    "handle_skip": "InterviewOrchestrator",
    "handle_end": "InterviewOrchestrator",
    "generate_final_report": "ReportGenerator",
}


def _emit_domain_events(
    node_name: str,
    agent_name: str,
    session_id: str,
    trace_id: Optional[str],
    parent_event_id: Optional[str],
    state: InterviewState,
    result: Dict[str, Any],
) -> None:
    """Emit concise, factual domain events derived strictly from actual node outputs."""
    from app.services.agent_activity_service import AgentActivityEventType, AgentActivityService

    if node_name == "load_interview_plan":
        asked_cnt = len(state.get("asked_question_texts") or [])
        mem = state.get("candidate_memory") or {}
        if asked_cnt or mem:
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_id,
                parent_event_id=parent_event_id,
                agent_name="MemoryChecker",
                node_name=node_name,
                event_type=AgentActivityEventType.MEMORY_CHECKED,
                action_name="Check candidate & job-opening history",
                safe_output_summary=f"Loaded {asked_cnt} prior questions to enforce no-repeat policy.",
                decision_summary="Excluded previously delivered questions for this candidate and job opening.",
            )
    elif node_name == "select_first_question":
        q = result.get("current_question") or state.get("current_question") or {}
        if q:
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_id,
                parent_event_id=parent_event_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=AgentActivityEventType.QUESTION_SELECTED,
                action_name="Select opening question",
                safe_output_summary=f"Skill: {q.get('skill', 'General')} | Difficulty: {q.get('difficulty', 'mid')}",
                decision_summary="Selected initial planned question aligned to job profile.",
            )
    elif node_name == "classify_intent":
        intent = result.get("intent") or "ANSWER"
        AgentActivityService.emit(
            session_id=session_id,
            trace_id=trace_id,
            parent_event_id=parent_event_id,
            agent_name=agent_name,
            node_name=node_name,
            event_type=AgentActivityEventType.DECISION_MADE,
            action_name="Classify candidate intent",
            safe_output_summary=f"Intent={intent}",
            decision_summary=f"Classified candidate message as {intent}.",
        )
    elif node_name == "merge_evaluations":
        avg = result.get("average_score")
        if avg is not None:
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_id,
                parent_event_id=parent_event_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=AgentActivityEventType.ANSWER_EVALUATED,
                action_name="Merge technical & communication evaluations",
                safe_output_summary=f"Average score: {avg:.1f}/10",
                decision_summary=f"Combined parallel technical and communication scores (avg={avg:.1f}).",
            )
    elif node_name == "score_optimizer":
        opt = result.get("optimizer_decision")
        avg = state.get("average_score")
        if opt:
            reason = (
                f"Selected an adaptive follow-up because average score ({avg}) was below threshold."
                if opt == "ASK_TARGETED_FOLLOW_UP"
                else f"Proceeding to adaptive next-step decision ({opt})."
            )
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_id,
                parent_event_id=parent_event_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=AgentActivityEventType.DECISION_MADE,
                action_name="Optimize interview loop",
                safe_output_summary=f"Decision={opt}",
                decision_summary=reason,
            )
    elif node_name == "decide_next_step":
        dec = result.get("adaptive_decision") or {}
        action = dec.get("action", "NEXT_EXISTING_QUESTION")
        reasoning = dec.get("reasoning") or f"Action={action}"
        AgentActivityService.emit(
            session_id=session_id,
            trace_id=trace_id,
            parent_event_id=parent_event_id,
            agent_name=agent_name,
            node_name=node_name,
            event_type=AgentActivityEventType.DECISION_MADE,
            action_name="Adaptive next-step decision",
            safe_output_summary=f"Action={action} | Difficulty={dec.get('target_difficulty')} | Skill={dec.get('target_competency')}",
            decision_summary=reasoning,
        )
        traces = result.get("execution_trace") or []
        if traces and traces[-1].get("error"):
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_id,
                parent_event_id=parent_event_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=AgentActivityEventType.FALLBACK_ACTIVATED,
                action_name="Deterministic adaptive fallback activated",
                status="completed",
                safe_output_summary=str(traces[-1].get("error")),
            )
    elif node_name == "proceed_next_question":
        if result.get("interview_status") == "completed":
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_id,
                parent_event_id=parent_event_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=AgentActivityEventType.INTERVIEW_COMPLETED,
                action_name="Complete interview progression",
                decision_summary="Completed the interview because planned competencies were evaluated.",
            )
        elif result.get("current_question"):
            q = result["current_question"]
            dec_action = (state.get("adaptive_decision") or {}).get("action", "")
            ev_type = (
                AgentActivityEventType.QUESTION_GENERATED
                if dec_action
                in ("GENERATE_ADAPTIVE_QUESTION", "REVISIT_WEAK_TOPIC", "INCREASE_DIFFICULTY", "DECREASE_DIFFICULTY")
                else AgentActivityEventType.QUESTION_SELECTED
            )
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_id,
                parent_event_id=parent_event_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=ev_type,
                action_name="Deliver next question",
                safe_output_summary=f"Skill: {q.get('skill', 'General')} | Difficulty: {q.get('difficulty', 'mid')}",
                decision_summary=f"Selected next question for competency '{q.get('skill', 'General')}'.",
            )
    elif node_name == "generate_final_report":
        AgentActivityService.emit(
            session_id=session_id,
            trace_id=trace_id,
            parent_event_id=parent_event_id,
            agent_name=agent_name,
            node_name=node_name,
            event_type=AgentActivityEventType.INTERVIEW_COMPLETED,
            action_name="Finalize evaluation report",
            decision_summary="Generated final multi-dimensional evaluation report and learning plan.",
        )


def _instrument_node(node_name: str, fn: Callable[[InterviewState], Dict[str, Any]]) -> Callable[[InterviewState], Dict[str, Any]]:
    agent_name = _NODE_AGENT_MAP.get(node_name, node_name)

    def wrapper(state: InterviewState) -> Dict[str, Any]:
        from app.services.agent_activity_service import (
            AgentActivityEventType,
            AgentActivityService,
            get_active_trace_context,
        )

        session_id = str(state.get("session_id") or "")
        ctx = get_active_trace_context() or {}
        trace_id = ctx.get("trace_id")
        started_at = datetime.now(timezone.utc)
        t0 = time.perf_counter()

        started_ev = AgentActivityService.emit(
            session_id=session_id,
            trace_id=trace_id,
            agent_name=agent_name,
            node_name=node_name,
            event_type=AgentActivityEventType.NODE_STARTED,
            action_name=f"Execute {node_name}",
            status="running",
            started_at=started_at,
            safe_input_summary=f"question_index={state.get('current_question_index', 0)} status={state.get('interview_status')}",
        )
        parent_id = started_ev.event_id if started_ev else ctx.get("parent_event_id")

        try:
            result = fn(state) or {}
        except Exception as exc:
            duration_ms = (time.perf_counter() - t0) * 1000.0
            AgentActivityService.emit(
                session_id=session_id,
                trace_id=trace_id,
                parent_event_id=parent_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=AgentActivityEventType.GRAPH_FAILED,
                action_name=f"Node {node_name} failed",
                status="failed",
                started_at=started_at,
                completed_at=datetime.now(timezone.utc),
                duration_ms=duration_ms,
                error_code=type(exc).__name__,
                safe_output_summary=str(exc)[:180],
            )
            raise

        duration_ms = (time.perf_counter() - t0) * 1000.0
        AgentActivityService.emit(
            session_id=session_id,
            trace_id=trace_id,
            parent_event_id=parent_id,
            agent_name=agent_name,
            node_name=node_name,
            event_type=AgentActivityEventType.NODE_COMPLETED,
            action_name=f"Completed {node_name}",
            status="completed",
            started_at=started_at,
            completed_at=datetime.now(timezone.utc),
            duration_ms=duration_ms,
            safe_output_summary=f"updated_keys={', '.join(sorted(result.keys())[:6])}" if result else "ok",
        )
        _emit_domain_events(node_name, agent_name, session_id, trace_id, parent_id, state, result)
        return result

    return wrapper


def _instrument_route(router_name: str, agent_name: str, fn: Callable[[InterviewState], Any]) -> Callable[[InterviewState], Any]:
    def wrapper(state: InterviewState) -> Any:
        from app.services.agent_activity_service import (
            AgentActivityEventType,
            AgentActivityService,
            get_active_trace_context,
        )

        selected = fn(state)
        session_id = str(state.get("session_id") or "")
        ctx = get_active_trace_context() or {}
        AgentActivityService.emit(
            session_id=session_id,
            trace_id=ctx.get("trace_id"),
            parent_event_id=ctx.get("parent_event_id"),
            agent_name=agent_name,
            node_name=router_name,
            event_type=AgentActivityEventType.ROUTE_SELECTED,
            action_name=f"Route via {router_name}",
            status="completed",
            selected_route=str(selected),
            decision_summary=f"{router_name} routed execution to '{selected}'.",
        )
        return selected

    return wrapper


def route_entry_point(state: InterviewState) -> Literal["initialize_session", "classify_intent"]:
    """Conditional entry router: determines whether to initialize session or process message."""
    if state.get("candidate_answer"):
        return "classify_intent"
    return "initialize_session"


def build_interview_graph(checkpointer: Optional[Any] = None) -> Any:
    """Build and compile the complete AI Mock Interview LangGraph StateGraph.

    Supports:
    1. Session initialization & plan loading (when candidate_answer is not provided)
    2. Message processing & intent classification
    3. Parallel technical & communication evaluation
    4. Evaluation merging & score calculation
    5. Score & Loop Optimizer with follow-up decisions
    6. Targeted follow-up question generation
    7. Hint and clarification handling
    8. Skip and early termination handling
    9. Question progression and comprehensive final report generation
    """
    logger.info("Building complete interview StateGraph...")
    builder = StateGraph(InterviewState)

    # 1. Register Initialization Nodes
    builder.add_node("initialize_session", _instrument_node("initialize_session", initialize_session_node))
    builder.add_node("load_interview_plan", _instrument_node("load_interview_plan", load_interview_plan_node))
    builder.add_node("select_first_question", _instrument_node("select_first_question", select_first_question_node))

    # 2. Register Execution & Intent Nodes
    builder.add_node("classify_intent", _instrument_node("classify_intent", classify_intent_node))
    builder.add_node("dispatch_answer", _instrument_node("dispatch_answer", dispatch_answer_node))

    # 3. Register Parallel Evaluator & Merge Nodes
    builder.add_node("evaluate_technical", _instrument_node("evaluate_technical", evaluate_technical_node))
    builder.add_node("evaluate_communication", _instrument_node("evaluate_communication", evaluate_communication_node))
    builder.add_node("merge_evaluations", _instrument_node("merge_evaluations", merge_evaluations_node))
    builder.add_node("score_optimizer", _instrument_node("score_optimizer", score_optimizer_node))

    # 4. Register Follow-up, Adaptive Decision, Tool Execution & Progression Nodes
    builder.add_node("generate_follow_up", _instrument_node("generate_follow_up", generate_follow_up_node))
    builder.add_node("decide_next_step", _instrument_node("decide_next_step", decide_next_step_node))
    builder.add_node("execute_tool", _instrument_node("execute_tool", execute_tool_node))
    builder.add_node("proceed_next_question", _instrument_node("proceed_next_question", proceed_next_question_node))

    # 5. Register Exception / Intent Handler Nodes
    builder.add_node("handle_hint", _instrument_node("handle_hint", handle_hint_node))
    builder.add_node("handle_repeat", _instrument_node("handle_repeat", handle_repeat_node))
    builder.add_node("handle_clarification", _instrument_node("handle_clarification", handle_clarification_node))
    builder.add_node("handle_skip", _instrument_node("handle_skip", handle_skip_node))
    builder.add_node("handle_end", _instrument_node("handle_end", handle_end_node))
    builder.add_node("generate_final_report", _instrument_node("generate_final_report", generate_final_report_node))

    # --- Edge Connections ---

    # Entry point routing
    builder.add_conditional_edges(
        START,
        _instrument_route("route_entry_point", "InterviewOrchestrator", route_entry_point),
        {
            "initialize_session": "initialize_session",
            "classify_intent": "classify_intent",
        },
    )

    # Initialization linear flow
    builder.add_edge("initialize_session", "load_interview_plan")
    builder.add_edge("load_interview_plan", "select_first_question")
    builder.add_edge("select_first_question", END)

    # Intent routing branches
    builder.add_conditional_edges(
        "classify_intent",
        _instrument_route("route_by_intent", "IntentClassifier", route_by_intent),
        {
            "dispatch_answer": "dispatch_answer",
            "handle_hint": "handle_hint",
            "handle_repeat": "handle_repeat",
            "handle_clarification": "handle_clarification",
            "handle_skip": "handle_skip",
            "handle_end": "handle_end",
        },
    )

    # Parallel evaluation fan-out
    builder.add_edge("dispatch_answer", "evaluate_technical")
    builder.add_edge("dispatch_answer", "evaluate_communication")

    # Parallel evaluation fan-in to merge
    builder.add_edge("evaluate_technical", "merge_evaluations")
    builder.add_edge("evaluate_communication", "merge_evaluations")

    # Merge -> Optimizer
    builder.add_edge("merge_evaluations", "score_optimizer")

    # Optimizer conditional decision: follow-up or adaptive next-step decision
    builder.add_conditional_edges(
        "score_optimizer",
        _instrument_route("route_by_optimizer_decision", "ScoreOptimizer", route_by_optimizer_decision),
        {
            "generate_follow_up": "generate_follow_up",
            "decide_next_step": "decide_next_step",
        },
    )

    # Adaptive decision node routes into tool execution or question progression / completion
    builder.add_conditional_edges(
        "decide_next_step",
        _instrument_route("route_by_adaptive_decision", "AdaptiveInterviewer", route_by_adaptive_decision),
        {
            "execute_tool": "execute_tool",
            "complete_interview": "proceed_next_question",
            "adaptive_question": "proceed_next_question",
            "next_existing_question": "proceed_next_question",
        },
    )
    builder.add_edge("execute_tool", "decide_next_step")

    # Follow-up -> return to candidate interaction
    builder.add_edge("generate_follow_up", END)

    # Hint / Repeat / Clarification -> return to candidate interaction
    builder.add_edge("handle_hint", END)
    builder.add_edge("handle_repeat", END)
    builder.add_edge("handle_clarification", END)

    # Progression / Skip -> check if completed
    builder.add_conditional_edges(
        "proceed_next_question",
        _instrument_route("route_by_interview_completion", "AdaptiveInterviewer", route_by_interview_completion),
        {
            "generate_final_report": "generate_final_report",
            "end": END,
        },
    )
    builder.add_conditional_edges(
        "handle_skip",
        _instrument_route("route_by_interview_completion", "InterviewOrchestrator", route_by_interview_completion),
        {
            "generate_final_report": "generate_final_report",
            "end": END,
        },
    )

    # End requested -> final report
    builder.add_edge("handle_end", "generate_final_report")

    # Final report -> complete
    builder.add_edge("generate_final_report", END)

    compiled_graph = builder.compile(checkpointer=checkpointer)
    logger.info("Complete interview StateGraph compiled successfully.")
    return compiled_graph
