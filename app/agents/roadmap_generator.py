import json
import re
from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.core.observability import track_agent_execution
from app.core.resilience import get_routed_chat_model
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


class CareerTrackItemLLM(BaseModel):
    track_name: str
    short_description: str
    required_skills: List[str] = Field(default_factory=list)
    estimated_difficulty: str = "intermediate"
    estimated_duration: str = "6-8 weeks"
    recommendation_reason: str = ""
    is_top_recommended: bool = False


class CareerTrackRecommendationList(BaseModel):
    tracks: List[CareerTrackItemLLM] = Field(default_factory=list)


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
        try:
            return get_routed_chat_model(
                agent_name="RoadmapGenerator",
                temperature=0.2,
                requires_structured_output=True,
            )
        except Exception:
            return None

    def recommend_career_tracks(
        self,
        job_title: Optional[str] = None,
        existing_skills: Optional[List[str]] = None,
        experience_level: str = "mid",
        missing_skills: Optional[List[str]] = None,
        db: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        """Recommend 4-5 suitable career tracks without ever auto-selecting one."""
        skills = [s.strip() for s in (existing_skills or []) if s and s.strip()]
        skills_lower = {s.lower() for s in skills}
        role_hint = (job_title or "").strip()

        llm = self._get_llm()
        raw_tracks: List[CareerTrackItemLLM] = []
        if llm is not None:
            with track_agent_execution("RoadmapTrackAdvisor", db=db) as ctx:
                try:
                    structured = llm.with_structured_output(CareerTrackRecommendationList)
                    prompt = (
                        f"Job Title Hint: {role_hint or 'Not specified'}\n"
                        f"Experience Level: {experience_level}\n"
                        f"Existing Skills: {', '.join(skills[:25]) or 'Not specified'}\n"
                        f"Identified Skill Gaps: {', '.join((missing_skills or [])[:15]) or 'None'}\n\n"
                        "Suggest 4 to 5 distinct, realistic career tracks for this candidate. "
                        "Do NOT select a single final track—present multiple strong options so the user can choose."
                    )
                    res = structured.invoke([
                        SystemMessage(content="You are an expert Career Track Advisor. Return structured career track suggestions."),
                        HumanMessage(content=prompt),
                    ])
                    ctx["iterations"] = 1
                    raw_tracks = list(res.tracks or [])[:5]
                except Exception as exc:
                    logger.warning(f"LLM track recommendation fallback activated: {exc}")

        if not raw_tracks:
            raw_tracks = self._deterministic_track_suggestions(role_hint, skills, experience_level)

        formatted: List[Dict[str, Any]] = []
        for idx, t in enumerate(raw_tracks):
            req = [s.strip() for s in t.required_skills if s and s.strip()]
            user_has = [s for s in req if s.lower() in skills_lower]
            missing = [s for s in req if s.lower() not in skills_lower]
            diff = t.estimated_difficulty.lower() if t.estimated_difficulty else "intermediate"
            if diff not in ("beginner", "intermediate", "advanced"):
                diff = "intermediate"
            formatted.append({
                "track_name": t.track_name,
                "short_description": t.short_description,
                "required_skills": req,
                "user_has_skills": user_has,
                "missing_skills": missing,
                "estimated_difficulty": diff,
                "estimated_duration": t.estimated_duration or "6-8 weeks",
                "recommendation_reason": t.recommendation_reason or f"Matches your {role_hint or 'technical'} profile.",
                "is_top_recommended": bool(t.is_top_recommended) if any(x.is_top_recommended for x in raw_tracks) else (idx == 0),
            })
        return formatted

    def _deterministic_track_suggestions(
        self,
        role_hint: str,
        skills: List[str],
        experience_level: str,
    ) -> List[CareerTrackItemLLM]:
        rl = (role_hint + " " + " ".join(skills)).lower()
        if any(k in rl for k in ("data", "sql", "spark", "airflow", "etl", "kafka", "dbt", "warehouse")):
            return [
                CareerTrackItemLLM(
                    track_name="Data Engineering",
                    short_description="Build reliable batch and streaming ETL/ELT pipelines, data lakes, and warehouses.",
                    required_skills=["SQL", "Python", "Apache Airflow", "Apache Spark", "Data Modeling", "Docker", "PostgreSQL"],
                    estimated_difficulty="intermediate",
                    estimated_duration="8-10 weeks",
                    recommendation_reason="Strong alignment with data pipeline, SQL, and orchestration capabilities.",
                    is_top_recommended=True,
                ),
                CareerTrackItemLLM(
                    track_name="Analytics Engineering",
                    short_description="Transform raw warehouse data into tested, documented business models using dbt and SQL.",
                    required_skills=["SQL", "dbt", "Data Modeling", "Snowflake / BigQuery", "CI/CD", "Data Quality Testing"],
                    estimated_difficulty="intermediate",
                    estimated_duration="6-8 weeks",
                    recommendation_reason="Ideal if you enjoy analytical SQL, dimensional modeling, and stakeholder metrics.",
                ),
                CareerTrackItemLLM(
                    track_name="Big Data Engineering",
                    short_description="Design distributed compute and real-time event streaming architectures at petabyte scale.",
                    required_skills=["Apache Spark", "Kafka", "Python / Scala", "Distributed Systems", "Parquet / Iceberg", "Kubernetes"],
                    estimated_difficulty="advanced",
                    estimated_duration="10-12 weeks",
                    recommendation_reason="Focuses on high-throughput distributed processing and streaming internals.",
                ),
                CareerTrackItemLLM(
                    track_name="Cloud Data Engineering",
                    short_description="Architect managed cloud data platforms across AWS, GCP, or Azure with IaC and governance.",
                    required_skills=["SQL", "Python", "Terraform", "Cloud Storage & Warehouses", "IAM & Security", "CI/CD"],
                    estimated_difficulty="intermediate",
                    estimated_duration="8 weeks",
                    recommendation_reason="Combines core data engineering with cloud infrastructure automation.",
                ),
                CareerTrackItemLLM(
                    track_name="Data Platform Engineering",
                    short_description="Build self-service internal data tooling, observability, orchestration, and catalog platforms.",
                    required_skills=["Python", "Kubernetes", "Apache Airflow", "Terraform", "Observability", "System Design"],
                    estimated_difficulty="advanced",
                    estimated_duration="10-12 weeks",
                    recommendation_reason="Best suited for platform-minded engineers enabling data teams at scale.",
                ),
            ]
        if any(k in rl for k in ("ai", "ml", "machine learning", "llm", "nlp", "pytorch")):
            return [
                CareerTrackItemLLM(
                    track_name="AI & LLM Engineering",
                    short_description="Build production LLM agents, RAG pipelines, evaluation harnesses, and tool-calling systems.",
                    required_skills=["Python", "LangGraph", "RAG & Vector DBs", "Prompt Engineering", "Evaluation", "FastAPI"],
                    estimated_difficulty="intermediate",
                    estimated_duration="8 weeks",
                    recommendation_reason="Matches AI/LLM application engineering patterns.",
                    is_top_recommended=True,
                ),
                CareerTrackItemLLM(
                    track_name="Machine Learning Engineering",
                    short_description="Train, tune, deploy, and monitor classical and deep learning models in production.",
                    required_skills=["Python", "PyTorch / Scikit-Learn", "Feature Engineering", "Model Evaluation", "Docker", "MLOps"],
                    estimated_difficulty="intermediate",
                    estimated_duration="8-10 weeks",
                    recommendation_reason="Strong fit for end-to-end model lifecycle ownership.",
                ),
                CareerTrackItemLLM(
                    track_name="MLOps & AI Infrastructure",
                    short_description="Scale model serving, GPU orchestration, experiment tracking, and CI/CD for ML.",
                    required_skills=["Kubernetes", "Docker", "MLflow", "CI/CD", "Observability", "Python"],
                    estimated_difficulty="advanced",
                    estimated_duration="10 weeks",
                    recommendation_reason="Ideal for infrastructure-focused ML engineers.",
                ),
                CareerTrackItemLLM(
                    track_name="Data Science & Applied Analytics",
                    short_description="Drive product decisions through experimentation, causal inference, and predictive modeling.",
                    required_skills=["Python", "SQL", "Statistics & A/B Testing", "Scikit-Learn", "Data Visualization"],
                    estimated_difficulty="beginner" if experience_level in ("entry", "junior") else "intermediate",
                    estimated_duration="6-8 weeks",
                    recommendation_reason="Focuses on statistical rigor and business experimentation.",
                ),
            ]
        # Default Software / Backend / Fullstack / Cloud tracks
        base_title = role_hint or "Backend Engineering"
        return [
            CareerTrackItemLLM(
                track_name=base_title,
                short_description=f"Deepen core architecture, testing, and production readiness for {base_title}.",
                required_skills=["Python / TypeScript", "REST APIs", "PostgreSQL", "System Design", "Testing", "Docker"],
                estimated_difficulty="intermediate",
                estimated_duration="8 weeks",
                recommendation_reason=f"Directly aligned with your target role ({base_title}).",
                is_top_recommended=True,
            ),
            CareerTrackItemLLM(
                track_name="Full Stack Engineering",
                short_description="Master end-to-end web development across React, TypeScript, APIs, and relational databases.",
                required_skills=["React", "TypeScript", "FastAPI / Node.js", "PostgreSQL", "Testing", "Docker"],
                estimated_difficulty="intermediate",
                estimated_duration="8-10 weeks",
                recommendation_reason="Broadens frontend and backend product delivery capabilities.",
            ),
            CareerTrackItemLLM(
                track_name="Cloud & DevOps Engineering",
                short_description="Automate infrastructure, CI/CD pipelines, containers, and production observability.",
                required_skills=["Docker", "Kubernetes", "Terraform", "CI/CD", "Linux", "Monitoring"],
                estimated_difficulty="intermediate",
                estimated_duration="8 weeks",
                recommendation_reason="Strengthens deployment, reliability, and infrastructure automation.",
            ),
            CareerTrackItemLLM(
                track_name="Distributed Systems & Architecture",
                short_description="Design fault-tolerant, high-throughput services, caching, and event-driven architectures.",
                required_skills=["System Design", "Kafka / Queues", "Redis", "PostgreSQL", "Observability", "Concurrency"],
                estimated_difficulty="advanced",
                estimated_duration="10-12 weeks",
                recommendation_reason="Prepares you for senior/staff system architecture interviews.",
            ),
        ]

    def generate(
        self,
        job_role: str,
        skill_gap: Optional[SkillGapAnalysis] = None,
        resume_analysis: Optional[ResumeJobAnalysis] = None,
        db: Optional[Session] = None,
        roadmap_config: Optional[Dict[str, Any]] = None,
        selected_track: Optional[Dict[str, Any]] = None,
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

        # 3. Enrich with user-selected Career Track requirements & missing skills
        if selected_track:
            for req in (selected_track.get("missing_skills") or []):
                if req and req.lower() not in seen_skills:
                    seen_skills.add(req.lower())
                    prioritized_skills.append({
                        "skill_name": req,
                        "category": "Technical Skills",
                        "current_proficiency": 20.0,
                        "target_proficiency": 80.0,
                        "gap_score": 60.0,
                        "priority": "high",
                        "source": "selected_track",
                        "weaknesses": [f"Required for selected track '{job_role}'."],
                        "recommendations": [f"Complete hands-on labs and projects in {req}."],
                        "_rank": 24.0,
                    })
            for req in (selected_track.get("required_skills") or []):
                if req and req.lower() not in seen_skills:
                    seen_skills.add(req.lower())
                    prioritized_skills.append({
                        "skill_name": req,
                        "category": "Role-Specific Skills",
                        "current_proficiency": 60.0,
                        "target_proficiency": 85.0,
                        "gap_score": 25.0,
                        "priority": "medium",
                        "source": "selected_track",
                        "weaknesses": [],
                        "recommendations": [f"Deepen production mastery of {req} for {job_role}."],
                        "_rank": 14.0,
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
