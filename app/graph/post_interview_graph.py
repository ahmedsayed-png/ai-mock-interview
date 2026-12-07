from typing import Any, Dict, Optional
from typing_extensions import TypedDict
from langgraph.graph import END, START, StateGraph

from app.core.logging import get_logger
from app.core.security import ActorContext, Role
from app.database.connection import SessionLocal
from app.services.roadmap_service import RoadmapService
from app.services.skill_gap_service import SkillGapService

logger = get_logger(__name__)


class PostInterviewJourneyState(TypedDict, total=False):
    """LangGraph state for post-interview Skill Gap -> Personalized Learning Roadmap pipeline."""

    session_id: str
    candidate_id: Optional[str]
    resume_analysis_id: Optional[str]
    force_regenerate: bool
    skill_gap_analysis_id: Optional[str]
    skill_gap_readiness_score: Optional[float]
    roadmap_id: Optional[str]
    roadmap_version: Optional[int]
    error: Optional[str]


def run_skill_gap_node(state: PostInterviewJourneyState) -> Dict[str, Any]:
    """Node 1: Compute and persist Skill Gap Analysis for a completed interview."""
    db = SessionLocal()
    try:
        actor = ActorContext(
            actor=state.get("candidate_id") or "system_journey",
            role=Role.SYSTEM_SERVICE,
            authenticated=False,
        )
        svc = SkillGapService(db=db)
        sg = svc.generate_for_session(
            session_id=state["session_id"],
            actor=actor,
            resume_analysis_id=state.get("resume_analysis_id"),
            candidate_id=state.get("candidate_id"),
            force_regenerate=bool(state.get("force_regenerate", False)),
        )
        return {
            "skill_gap_analysis_id": sg.id,
            "skill_gap_readiness_score": sg.overall_readiness_score,
        }
    except Exception as exc:
        logger.warning(f"Post-interview skill_gap_node failed: {exc}")
        return {"error": str(exc)}
    finally:
        db.close()


def run_roadmap_node(state: PostInterviewJourneyState) -> Dict[str, Any]:
    """Node 2: Generate/regenerate Personalized Learning Roadmap preserving completed tasks."""
    if state.get("error") or not state.get("skill_gap_analysis_id"):
        return {}
    db = SessionLocal()
    try:
        actor = ActorContext(
            actor=state.get("candidate_id") or "system_journey",
            role=Role.SYSTEM_SERVICE,
            authenticated=False,
        )
        svc = RoadmapService(db=db)
        rm = svc.generate_roadmap(
            actor=actor,
            candidate_id=state.get("candidate_id"),
            skill_gap_analysis_id=state.get("skill_gap_analysis_id"),
            resume_analysis_id=state.get("resume_analysis_id"),
            session_id=state.get("session_id"),
            regenerate=True,
        )
        return {
            "roadmap_id": rm.id,
            "roadmap_version": rm.version,
        }
    except Exception as exc:
        logger.warning(f"Post-interview roadmap_node failed: {exc}")
        return {"error": str(exc)}
    finally:
        db.close()


def build_post_interview_graph() -> Any:
    """Build and compile the post-interview Skill Gap -> Learning Roadmap LangGraph subgraph."""
    builder = StateGraph(PostInterviewJourneyState)
    builder.add_node("skill_gap_analysis", run_skill_gap_node)
    builder.add_node("learning_roadmap", run_roadmap_node)
    builder.add_edge(START, "skill_gap_analysis")
    builder.add_edge("skill_gap_analysis", "learning_roadmap")
    builder.add_edge("learning_roadmap", END)
    return builder.compile()
