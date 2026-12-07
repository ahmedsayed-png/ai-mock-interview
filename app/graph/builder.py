from typing import Any, Dict, Literal, Optional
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
    route_by_intent,
    route_by_interview_completion,
    route_by_optimizer_decision,
)
from app.graph.state import InterviewState

logger = get_logger(__name__)


def dispatch_answer_node(state: InterviewState) -> Dict[str, Any]:
    """Parallel fan-out dispatch node for technical and communication evaluators."""
    return {}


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
    builder.add_node("initialize_session", initialize_session_node)
    builder.add_node("load_interview_plan", load_interview_plan_node)
    builder.add_node("select_first_question", select_first_question_node)

    # 2. Register Execution & Intent Nodes
    builder.add_node("classify_intent", classify_intent_node)
    builder.add_node("dispatch_answer", dispatch_answer_node)

    # 3. Register Parallel Evaluator & Merge Nodes
    builder.add_node("evaluate_technical", evaluate_technical_node)
    builder.add_node("evaluate_communication", evaluate_communication_node)
    builder.add_node("merge_evaluations", merge_evaluations_node)
    builder.add_node("score_optimizer", score_optimizer_node)

    # 4. Register Follow-up & Progression Nodes
    builder.add_node("generate_follow_up", generate_follow_up_node)
    builder.add_node("proceed_next_question", proceed_next_question_node)

    # 5. Register Exception / Intent Handler Nodes
    builder.add_node("handle_hint", handle_hint_node)
    builder.add_node("handle_repeat", handle_repeat_node)
    builder.add_node("handle_clarification", handle_clarification_node)
    builder.add_node("handle_skip", handle_skip_node)
    builder.add_node("handle_end", handle_end_node)
    builder.add_node("generate_final_report", generate_final_report_node)

    # --- Edge Connections ---

    # Entry point routing
    builder.add_conditional_edges(
        START,
        route_entry_point,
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
        route_by_intent,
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

    # Optimizer conditional decision: follow-up or proceed
    builder.add_conditional_edges(
        "score_optimizer",
        route_by_optimizer_decision,
        {
            "generate_follow_up": "generate_follow_up",
            "proceed_next_question": "proceed_next_question",
        },
    )

    # Follow-up -> return to candidate interaction
    builder.add_edge("generate_follow_up", END)

    # Hint / Repeat / Clarification -> return to candidate interaction
    builder.add_edge("handle_hint", END)
    builder.add_edge("handle_repeat", END)
    builder.add_edge("handle_clarification", END)

    # Progression / Skip -> check if completed
    builder.add_conditional_edges(
        "proceed_next_question",
        route_by_interview_completion,
        {
            "generate_final_report": "generate_final_report",
            "end": END,
        },
    )
    builder.add_conditional_edges(
        "handle_skip",
        route_by_interview_completion,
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
