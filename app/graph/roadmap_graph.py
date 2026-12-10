"""LangGraph subgraph for User-Controlled Career Track Recommendation, Selection & Roadmap Generation."""

import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Literal, Optional, TypedDict
from langgraph.graph import END, START, StateGraph

from app.agents.roadmap_generator import RoadmapGenerator
from app.core.logging import get_logger
from app.services.agent_activity_service import (
    AgentActivityEventType,
    AgentActivityService,
    get_active_trace_context,
)

logger = get_logger(__name__)


class RoadmapGraphState(TypedDict, total=False):
    workflow_id: str
    stage: Literal["waiting_for_track_selection", "waiting_for_configuration", "generating_roadmap"]
    original_job_title: Optional[str]
    resume_profile: Optional[Dict[str, Any]]
    resume_analysis: Optional[Any]
    skill_gap_analysis: Optional[Any]
    extracted_skills: List[str]
    missing_skills: List[str]
    experience_level: str
    suggested_tracks: List[Dict[str, Any]]
    track_comparison: List[Dict[str, Any]]
    selected_track: Optional[Dict[str, Any]]
    selection_confirmed: bool
    roadmap_config: Optional[Dict[str, Any]]
    generated_roadmap: Optional[Dict[str, Any]]
    workflow_status: str


def _wrap_roadmap_node(node_name: str, agent_name: str, fn: Callable[[RoadmapGraphState], Dict[str, Any]]):
    def wrapper(state: RoadmapGraphState) -> Dict[str, Any]:
        ctx = get_active_trace_context() or {}
        sid = ctx.get("session_id") or state.get("workflow_id") or ""
        trace_id = ctx.get("trace_id")
        started_at = datetime.now(timezone.utc)
        t0 = time.perf_counter()
        if sid:
            AgentActivityService.emit(
                session_id=sid,
                trace_id=trace_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=AgentActivityEventType.NODE_STARTED,
                action_name=f"Execute {node_name}",
                status="running",
                started_at=started_at,
            )
        result = fn(state) or {}
        dur = (time.perf_counter() - t0) * 1000.0
        if sid:
            AgentActivityService.emit(
                session_id=sid,
                trace_id=trace_id,
                agent_name=agent_name,
                node_name=node_name,
                event_type=AgentActivityEventType.NODE_COMPLETED,
                action_name=f"Completed {node_name}",
                status="completed",
                started_at=started_at,
                completed_at=datetime.now(timezone.utc),
                duration_ms=dur,
            )
        return result

    return wrapper


def analyze_resume_node(state: RoadmapGraphState) -> Dict[str, Any]:
    """Extract existing skills and experience level from uploaded Resume if present."""
    profile = state.get("resume_profile") or {}
    skills: List[str] = []
    for k in ("technical_skills", "tools_and_technologies", "soft_skills"):
        for item in profile.get(k) or []:
            if isinstance(item, str) and item.strip() and item not in skills:
                skills.append(item.strip())

    years = profile.get("years_of_experience_estimate")
    exp = state.get("experience_level") or "mid"
    if isinstance(years, (int, float)):
        if years < 2:
            exp = "junior"
        elif years >= 6:
            exp = "senior"
        else:
            exp = "mid"
    return {"extracted_skills": skills, "experience_level": exp}


def analyze_job_title_node(state: RoadmapGraphState) -> Dict[str, Any]:
    """Normalize desired Job Title and merge any role-specific context."""
    title = (state.get("original_job_title") or "").strip()
    return {"original_job_title": title or None}


def analyze_skill_gap_node(state: RoadmapGraphState) -> Dict[str, Any]:
    """Collect missing skills from SkillGapAnalysis and ResumeJobAnalysis."""
    missing: List[str] = list(state.get("missing_skills") or [])
    seen = {s.lower() for s in missing}

    sg = state.get("skill_gap_analysis")
    if sg and getattr(sg, "skill_breakdown", None):
        for item in sg.skill_breakdown:
            sn = item.get("skill_name")
            gap = item.get("gap_score")
            if sn and (gap is None or gap > 0) and sn.lower() not in seen:
                seen.add(sn.lower())
                missing.append(sn)

    ra = state.get("resume_analysis")
    if ra and getattr(ra, "missing_requirements", None):
        for m in ra.missing_requirements:
            req = m.get("requirement")
            if req and req.lower() not in seen:
                seen.add(req.lower())
                missing.append(req)

    return {"missing_skills": missing}


def recommend_tracks_node(state: RoadmapGraphState) -> Dict[str, Any]:
    """Generate multiple career track recommendations WITHOUT automatically selecting one."""
    gen = RoadmapGenerator()
    tracks = gen.recommend_career_tracks(
        job_title=state.get("original_job_title"),
        existing_skills=state.get("extracted_skills") or [],
        experience_level=state.get("experience_level") or "mid",
        missing_skills=state.get("missing_skills") or [],
    )
    ctx = get_active_trace_context() or {}
    sid = ctx.get("session_id") or state.get("workflow_id")
    if sid:
        AgentActivityService.emit(
            session_id=sid,
            trace_id=ctx.get("trace_id"),
            agent_name="RoadmapTrackAdvisor",
            node_name="recommend_tracks",
            event_type=AgentActivityEventType.DECISION_MADE,
            action_name="Recommend career tracks",
            safe_output_summary=f"Suggested {len(tracks)} career tracks for user selection.",
            decision_summary="Presented multiple career tracks; awaiting explicit user selection.",
        )
    return {
        "suggested_tracks": tracks,
        "selected_track": None,
        "selection_confirmed": False,
        "workflow_status": "awaiting_track_selection",
    }


def compare_tracks_node(state: RoadmapGraphState) -> Dict[str, Any]:
    """Produce structured side-by-side comparison metrics for suggested tracks."""
    comp = []
    for t in state.get("suggested_tracks") or []:
        comp.append({
            "track_name": t["track_name"],
            "required_skills_count": len(t.get("required_skills") or []),
            "matching_skills_count": len(t.get("user_has_skills") or []),
            "missing_skills_count": len(t.get("missing_skills") or []),
            "estimated_difficulty": t.get("estimated_difficulty", "intermediate"),
            "estimated_duration": t.get("estimated_duration", "6-8 weeks"),
        })
    return {"track_comparison": comp}


def validate_track_selection_node(state: RoadmapGraphState) -> Dict[str, Any]:
    """Block progression unless the user explicitly selected and confirmed a Career Track."""
    selected = state.get("selected_track") or {}
    track_name = (selected.get("track_name") or "").strip()
    if not state.get("selection_confirmed") or not track_name:
        raise ValueError("Career track selection must be explicitly confirmed by the user before proceeding.")

    ctx = get_active_trace_context() or {}
    sid = ctx.get("session_id") or state.get("workflow_id")
    if sid:
        AgentActivityService.emit(
            session_id=sid,
            trace_id=ctx.get("trace_id"),
            agent_name="RoadmapValidator",
            node_name="validate_track_selection",
            event_type=AgentActivityEventType.DECISION_MADE,
            action_name="Validated user track selection",
            safe_output_summary=f"Confirmed track: {track_name}",
            decision_summary=f"User explicitly confirmed '{track_name}' as the target career track.",
        )
    return {"workflow_status": "track_selected"}


def generate_roadmap_node(state: RoadmapGraphState) -> Dict[str, Any]:
    """Generate personalized roadmap strictly for the user-confirmed Career Track."""
    selected = state.get("selected_track") or {}
    track_name = (selected.get("track_name") or "").strip()
    if not state.get("selection_confirmed") or not track_name:
        raise ValueError("Cannot generate roadmap without confirmed track selection.")

    gen = RoadmapGenerator()
    generated = gen.generate(
        job_role=track_name,
        skill_gap=state.get("skill_gap_analysis"),
        resume_analysis=state.get("resume_analysis"),
        roadmap_config=state.get("roadmap_config"),
        selected_track=selected,
    )
    return {
        "generated_roadmap": generated,
        "workflow_status": "completed",
    }


def route_roadmap_stage(
    state: RoadmapGraphState,
) -> Literal["waiting_for_track_selection", "waiting_for_configuration", "generating_roadmap"]:
    stage = state.get("stage") or "waiting_for_track_selection"
    ctx = get_active_trace_context() or {}
    sid = ctx.get("session_id") or state.get("workflow_id")
    if sid:
        AgentActivityService.emit(
            session_id=sid,
            trace_id=ctx.get("trace_id"),
            agent_name="RoadmapOrchestrator",
            node_name="route_roadmap_stage",
            event_type=AgentActivityEventType.ROUTE_SELECTED,
            action_name="Route roadmap workflow stage",
            selected_route=stage,
            decision_summary=f"Routed roadmap workflow to '{stage}'.",
        )
    return stage


def route_after_validation(
    state: RoadmapGraphState,
) -> Literal["generate_roadmap", "end"]:
    if state.get("stage") == "generating_roadmap":
        return "generate_roadmap"
    return "end"


def build_roadmap_graph() -> Any:
    """Compile the LangGraph workflow for Career Track Recommendation, Selection & Roadmap Generation."""
    builder = StateGraph(RoadmapGraphState)
    builder.add_node("analyze_resume", _wrap_roadmap_node("analyze_resume", "ResumeAnalyzer", analyze_resume_node))
    builder.add_node("analyze_job_title", _wrap_roadmap_node("analyze_job_title", "JobTitleAnalyzer", analyze_job_title_node))
    builder.add_node("analyze_skill_gap", _wrap_roadmap_node("analyze_skill_gap", "SkillGapAnalyzer", analyze_skill_gap_node))
    builder.add_node("recommend_tracks", _wrap_roadmap_node("recommend_tracks", "RoadmapTrackAdvisor", recommend_tracks_node))
    builder.add_node("compare_tracks", _wrap_roadmap_node("compare_tracks", "TrackComparator", compare_tracks_node))
    builder.add_node("validate_track_selection", _wrap_roadmap_node("validate_track_selection", "RoadmapValidator", validate_track_selection_node))
    builder.add_node("generate_roadmap", _wrap_roadmap_node("generate_roadmap", "RoadmapGenerator", generate_roadmap_node))

    builder.add_conditional_edges(
        START,
        route_roadmap_stage,
        {
            "waiting_for_track_selection": "analyze_resume",
            "waiting_for_configuration": "validate_track_selection",
            "generating_roadmap": "validate_track_selection",
        },
    )

    builder.add_edge("analyze_resume", "analyze_job_title")
    builder.add_edge("analyze_job_title", "analyze_skill_gap")
    builder.add_edge("analyze_skill_gap", "recommend_tracks")
    builder.add_edge("recommend_tracks", "compare_tracks")
    builder.add_edge("compare_tracks", END)

    builder.add_conditional_edges(
        "validate_track_selection",
        route_after_validation,
        {
            "generate_roadmap": "generate_roadmap",
            "end": END,
        },
    )
    builder.add_edge("generate_roadmap", END)
    return builder.compile()
