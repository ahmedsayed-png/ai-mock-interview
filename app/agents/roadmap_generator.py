import json
import re
from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.core.observability import track_agent_execution
from app.database.models.resume import ResumeJobAnalysis
from app.database.models.skill_gap import SkillGapAnalysis
from app.prompts.roadmap import ROADMAP_SYSTEM_PROMPT, ROADMAP_USER_PROMPT

logger = get_logger(__name__)

# Curated catalog of verified official documentation URLs (never fabricate URLs)
_VERIFIED_RESOURCES: Dict[str, List[Dict[str, Any]]] = {
    "python": [
        {
            "title": "Python 3 Official Documentation",
            "resource_type": "official_docs",
            "source": "Python Software Foundation",
            "url": "https://docs.python.org/3/",
        },
        {
            "title": "Python AsyncIO Official Guide",
            "resource_type": "tutorial",
            "source": "Python Software Foundation",
            "url": "https://docs.python.org/3/library/asyncio.html",
        },
    ],
    "fastapi": [
        {
            "title": "FastAPI Official Documentation & Tutorial",
            "resource_type": "official_docs",
            "source": "FastAPI",
            "url": "https://fastapi.tiangolo.com/",
        }
    ],
    "postgresql": [
        {
            "title": "PostgreSQL Official Documentation",
            "resource_type": "official_docs",
            "source": "PostgreSQL Global Development Group",
            "url": "https://www.postgresql.org/docs/",
        }
    ],
    "sql": [
        {
            "title": "PostgreSQL SQL Language Reference",
            "resource_type": "official_docs",
            "source": "PostgreSQL Global Development Group",
            "url": "https://www.postgresql.org/docs/current/sql.html",
        }
    ],
    "sqlalchemy": [
        {
            "title": "SQLAlchemy 2.0 Documentation",
            "resource_type": "official_docs",
            "source": "SQLAlchemy",
            "url": "https://docs.sqlalchemy.org/",
        }
    ],
    "react": [
        {
            "title": "React Official Documentation",
            "resource_type": "official_docs",
            "source": "Meta / React Team",
            "url": "https://react.dev/",
        }
    ],
    "typescript": [
        {
            "title": "TypeScript Handbook",
            "resource_type": "official_docs",
            "source": "Microsoft TypeScript",
            "url": "https://www.typescriptlang.org/docs/",
        }
    ],
    "docker": [
        {
            "title": "Docker Official Documentation",
            "resource_type": "official_docs",
            "source": "Docker Inc.",
            "url": "https://docs.docker.com/",
        }
    ],
    "kubernetes": [
        {
            "title": "Kubernetes Official Documentation",
            "resource_type": "official_docs",
            "source": "Cloud Native Computing Foundation",
            "url": "https://kubernetes.io/docs/home/",
        }
    ],
    "langgraph": [
        {
            "title": "LangGraph Documentation",
            "resource_type": "official_docs",
            "source": "LangChain",
            "url": "https://langchain-ai.github.io/langgraph/",
        }
    ],
    "pytest": [
        {
            "title": "pytest Official Documentation",
            "resource_type": "official_docs",
            "source": "pytest-dev",
            "url": "https://docs.pytest.org/",
        }
    ],
}


def get_verified_resources(skill_name: str) -> List[Dict[str, Any]]:
    """Return verified official URLs if known; otherwise return title + source with url=None."""
    low = skill_name.lower()
    for key, entries in _VERIFIED_RESOURCES.items():
        if key in low:
            return [dict(e) for e in entries]

    # Never fabricate URLs for unknown/general topics
    return [
        {
            "title": f"{skill_name} Core Concepts & Best Practices",
            "resource_type": "article",
            "source": "Official Vendor Documentation / Engineering Reference",
            "url": None,
        },
        {
            "title": f"Hands-on {skill_name} Implementation Lab",
            "resource_type": "practical_exercise",
            "source": "Self-Guided Practice Project",
            "url": None,
        },
    ]


def normalize_task_key(skill_name: str, title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", skill_name.lower()).strip("-")
    t = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{s}::{t}"[:150]


class RoadmapOverviewLLM(BaseModel):
    overview: str = Field(default="")


class RoadmapGenerator:
    """Generates prioritized, phased learning roadmaps from Skill Gap and Resume analyses."""

    def __init__(self, llm: Optional[BaseChatModel] = None):
        self._custom_llm = llm

    def _get_llm(self) -> Optional[BaseChatModel]:
        if self._custom_llm is not None:
            return self._custom_llm
        if not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY in (
            "your_gemini_api_key_here",
            "mock-api-key-for-testing",
        ):
            return None
        return ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=0.2,
        )

    def generate(
        self,
        job_role: str,
        skill_gap: Optional[SkillGapAnalysis] = None,
        resume_analysis: Optional[ResumeJobAnalysis] = None,
        db: Optional[Session] = None,
    ) -> Dict[str, Any]:
        """Build a prioritized, phased learning roadmap combining interview and resume findings."""
        prioritized_skills: List[Dict[str, Any]] = []
        seen_skills: set[str] = set()

        # 1. Extract from Skill Gap Analysis (highest evidence priority)
        if skill_gap and skill_gap.skill_breakdown:
            for item in skill_gap.skill_breakdown:
                s_name = item.get("skill_name", "")
                if not s_name or s_name.lower() in seen_skills:
                    continue
                gap = item.get("gap_score")
                basis = item.get("evaluation_basis", "unevaluated")
                current = item.get("current_proficiency")
                expected = item.get("expected_proficiency") or 75.0

                # Skip skills already meeting expectations with zero gap
                if gap is not None and gap <= 0:
                    continue

                seen_skills.add(s_name.lower())
                gap_val = float(gap) if gap is not None else 25.0
                evidence_bonus = 20.0 if basis == "directly_evaluated" else (10.0 if basis == "inferred" else 0.0)
                dep_penalty = 5.0 if any(k in s_name.lower() for k in ("system design", "distributed", "architecture")) else 0.0
                rank_score = gap_val + evidence_bonus - dep_penalty

                if gap_val >= 25.0 or (basis == "directly_evaluated" and gap_val >= 15.0):
                    priority = "critical"
                elif gap_val >= 15.0:
                    priority = "high"
                elif gap_val >= 5.0:
                    priority = "medium"
                else:
                    priority = "low"

                prioritized_skills.append({
                    "skill_name": s_name,
                    "category": item.get("category", "Technical Skills"),
                    "current_proficiency": current,
                    "target_proficiency": expected,
                    "gap_score": gap,
                    "priority": priority,
                    "source": "interview" if basis != "unevaluated" else "role_requirement",
                    "weaknesses": item.get("weaknesses", []),
                    "recommendations": item.get("recommendations", []),
                    "_rank": rank_score,
                })

        # 2. Enrich with missing/weakly evidenced skills from Resume vs JD Analysis
        if resume_analysis:
            for m in (resume_analysis.missing_requirements or []):
                req = m.get("requirement", "")
                if not req or req.lower() in seen_skills:
                    continue
                seen_skills.add(req.lower())
                prioritized_skills.append({
                    "skill_name": req,
                    "category": "Role-Specific Skills" if "role" in m.get("category", "") else "Technical Skills",
                    "current_proficiency": None,
                    "target_proficiency": 75.0,
                    "gap_score": None,
                    "priority": "high" if "required" in m.get("category", "") else "medium",
                    "source": "resume_gap",
                    "weaknesses": [m.get("note", "Not evidenced on uploaded resume.")],
                    "recommendations": [f"Build hands-on proof of {req} and document measurable outcomes."],
                    "_rank": 22.0 if "required" in m.get("category", "") else 12.0,
                })

        if not prioritized_skills:
            prioritized_skills.append({
                "skill_name": f"{job_role} Core Mastery",
                "category": "Role-Specific Skills",
                "current_proficiency": 70.0,
                "target_proficiency": 85.0,
                "gap_score": 15.0,
                "priority": "medium",
                "source": "role_baseline",
                "weaknesses": [],
                "recommendations": [f"Practice advanced {job_role} scenarios and system trade-offs."],
                "_rank": 15.0,
            })

        # Sort by priority rank descending (foundational dependencies earlier via _rank)
        prioritized_skills.sort(key=lambda x: x["_rank"], reverse=True)

        # Build tasks across phases & weeks
        tasks: List[Dict[str, Any]] = []
        phases_map: Dict[int, Dict[str, Any]] = {
            1: {
                "phase_number": 1,
                "title": "Phase 1: Critical Gaps & Foundations",
                "goal": "Address highest-priority interview and job-description gaps first.",
                "weeks": [],
            },
            2: {
                "phase_number": 2,
                "title": "Phase 2: Applied Practice & System Depth",
                "goal": "Consolidate intermediate concepts with realistic implementation exercises.",
                "weeks": [],
            },
            3: {
                "phase_number": 3,
                "title": "Phase 3: Interview Readiness & Mock Validation",
                "goal": "Synthesize communication clarity and validate improvements in mock interviews.",
                "weeks": [],
            },
        }

        for idx, sk in enumerate(prioritized_skills[:9]):
            s_name = sk["skill_name"]
            prio = sk["priority"]
            phase_num = 1 if prio in ("critical", "high") and idx < 4 else (2 if idx < 7 else 3)
            week_num = (idx // 2) + 1
            difficulty = "beginner" if prio == "critical" else ("intermediate" if prio in ("high", "medium") else "advanced")
            est_mins = 90 if prio == "critical" else (60 if prio == "high" else 45)

            recs = sk.get("recommendations") or [f"Study core principles and edge cases of {s_name}."]
            title = f"Master {s_name}: Core Concepts & Applied Practice"
            task_key = normalize_task_key(s_name, title)

            tasks.append({
                "task_key": task_key,
                "phase_number": phase_num,
                "week_number": week_num,
                "title": title,
                "description": (
                    f"Targeted improvement plan for {s_name} "
                    f"(priority: {prio}, source: {sk['source']})."
                ),
                "skill_name": s_name,
                "skill_category": sk["category"],
                "priority": prio,
                "difficulty": difficulty,
                "estimated_minutes": est_mins,
                "learning_objectives": [
                    f"Close identified gap in {s_name} toward {sk['target_proficiency']}/100 target.",
                    "Articulate trade-offs, failure modes, and real-world examples clearly.",
                ],
                "instructions": " ".join(recs[:3]),
                "practical_exercise": (
                    f"Implement a focused mini-project or solve 3 scenario-based problems demonstrating {s_name}, "
                    "then explain your design decisions out loud in under 3 minutes."
                ),
                "completion_criteria": (
                    f"Complete the practical exercise and score >= {int(sk['target_proficiency'])}/100 "
                    f"on a follow-up {s_name} mock question."
                ),
                "resources": get_verified_resources(s_name),
            })

        # Populate weekly goals per phase
        for t in tasks:
            p = phases_map[t["phase_number"]]
            w_num = t["week_number"]
            existing_w = next((w for w in p["weeks"] if w["week_number"] == w_num), None)
            if not existing_w:
                p["weeks"].append({
                    "week_number": w_num,
                    "goal": f"Week {w_num}: Complete {t['skill_name']} milestones",
                    "skills": [t["skill_name"]],
                })
            elif t["skill_name"] not in existing_w["skills"]:
                existing_w["skills"].append(t["skill_name"])
                existing_w["goal"] = f"Week {w_num}: Focus on {', '.join(existing_w['skills'])}"

        phases = [p for p in phases_map.values() if p["weeks"]]
        total_hours = round(sum(t["estimated_minutes"] for t in tasks) / 60.0, 1)

        clean_target_skills = [
            {k: v for k, v in sk.items() if k != "_rank"}
            for sk in prioritized_skills[:9]
        ]

        overview = (
            f"Personalized {len(phases)}-phase learning roadmap for {job_role} covering "
            f"{len(clean_target_skills)} prioritized skills (~{total_hours} hours estimated)."
        )

        llm = self._get_llm()
        if llm is not None:
            with track_agent_execution("roadmap_generator", db=db) as ctx:
                try:
                    structured = llm.with_structured_output(RoadmapOverviewLLM)
                    res = structured.invoke([
                        SystemMessage(content=ROADMAP_SYSTEM_PROMPT),
                        HumanMessage(
                            content=ROADMAP_USER_PROMPT.format(
                                job_role=job_role,
                                skills_json=json.dumps(clean_target_skills, indent=2)[:5000],
                            )
                        ),
                    ])
                    if isinstance(res, RoadmapOverviewLLM) and res.overview:
                        overview = res.overview
                except Exception as exc:
                    ctx["status"] = "fallback"
                    logger.warning(f"LLM roadmap overview failed, using deterministic overview: {exc}")

        return {
            "title": f"Personalized Learning Roadmap — {job_role}",
            "overview": overview,
            "target_skills": clean_target_skills,
            "phases": phases,
            "estimated_total_hours": total_hours,
            "tasks": tasks,
        }
