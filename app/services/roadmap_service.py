import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session, joinedload

from app.agents.roadmap_generator import RoadmapGenerator
from app.core.logging import get_logger
from app.core.security import ActorContext, enforce_candidate_ownership, record_audit_event, resolve_candidate_id
from app.database.models.learning_roadmap import LearningRoadmap, LearningRoadmapTask
from app.database.models.resume import ResumeJobAnalysis
from app.database.models.skill_gap import SkillGapAnalysis

logger = get_logger(__name__)


class RoadmapService:
    """Service managing Personalized Learning Roadmaps, task progress, and versioned regeneration."""

    def __init__(self, db: Session, generator: Optional[RoadmapGenerator] = None):
        self.db = db
        self.generator = generator or RoadmapGenerator()

    def generate_roadmap(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
        skill_gap_analysis_id: Optional[str] = None,
        resume_analysis_id: Optional[str] = None,
        session_id: Optional[str] = None,
        job_role: Optional[str] = None,
        regenerate: bool = True,
    ) -> LearningRoadmap:
        resolved_cand = resolve_candidate_id(actor, candidate_id)

        skill_gap: Optional[SkillGapAnalysis] = None
        if skill_gap_analysis_id:
            skill_gap = self.db.query(SkillGapAnalysis).filter(SkillGapAnalysis.id == skill_gap_analysis_id).first()
            if not skill_gap:
                raise ValueError(f"Skill Gap Analysis '{skill_gap_analysis_id}' not found.")
            enforce_candidate_ownership(actor, skill_gap.owner_actor, skill_gap.candidate_id, candidate_id)
        elif session_id:
            skill_gap = self.db.query(SkillGapAnalysis).filter(SkillGapAnalysis.session_id == session_id).first()
            if skill_gap:
                enforce_candidate_ownership(actor, skill_gap.owner_actor, skill_gap.candidate_id, candidate_id)

        resume_analysis: Optional[ResumeJobAnalysis] = None
        if resume_analysis_id:
            resume_analysis = (
                self.db.query(ResumeJobAnalysis).filter(ResumeJobAnalysis.id == resume_analysis_id).first()
            )
            if not resume_analysis:
                raise ValueError(f"Resume analysis '{resume_analysis_id}' not found.")
            enforce_candidate_ownership(actor, resume_analysis.owner_actor, resume_analysis.candidate_id, candidate_id)
        elif skill_gap and skill_gap.resume_analysis_id:
            resume_analysis = (
                self.db.query(ResumeJobAnalysis)
                .filter(ResumeJobAnalysis.id == skill_gap.resume_analysis_id)
                .first()
            )

        effective_role = (
            job_role
            or (skill_gap.job_role if skill_gap else None)
            or (resume_analysis.job_title if resume_analysis else None)
            or "Software Engineer"
        )

        # Check existing active roadmap
        active_existing = (
            self.db.query(LearningRoadmap)
            .options(joinedload(LearningRoadmap.tasks))
            .filter(
                LearningRoadmap.candidate_id == resolved_cand,
                LearningRoadmap.is_active.is_(True),
            )
            .order_by(LearningRoadmap.version.desc())
            .first()
        )
        if active_existing and not regenerate:
            return active_existing

        # Gather historical task completion states by task_key to preserve progress across regeneration
        preserved_states: Dict[str, LearningRoadmapTask] = {}
        prev_tasks = (
            self.db.query(LearningRoadmapTask)
            .filter(
                LearningRoadmapTask.candidate_id == resolved_cand,
                LearningRoadmapTask.status.in_(["completed", "in_progress"]),
            )
            .order_by(LearningRoadmapTask.updated_at.desc())
            .all()
        )
        for pt in prev_tasks:
            if pt.task_key not in preserved_states:
                preserved_states[pt.task_key] = pt

        next_version = (active_existing.version + 1) if active_existing else 1
        if active_existing:
            active_existing.is_active = False
            self.db.add(active_existing)

        generated = self.generator.generate(
            job_role=effective_role,
            skill_gap=skill_gap,
            resume_analysis=resume_analysis,
            db=self.db,
        )

        now = datetime.now(timezone.utc)
        roadmap_id = str(uuid.uuid4())
        roadmap = LearningRoadmap(
            id=roadmap_id,
            candidate_id=resolved_cand,
            owner_actor=actor.actor,
            skill_gap_analysis_id=skill_gap.id if skill_gap else None,
            resume_analysis_id=resume_analysis.id if resume_analysis else None,
            session_id=session_id or (skill_gap.session_id if skill_gap else None),
            job_role=effective_role,
            version=next_version,
            title=generated["title"],
            overview=generated["overview"],
            target_skills=generated["target_skills"],
            phases=generated["phases"],
            estimated_total_hours=generated["estimated_total_hours"],
            overall_progress_pct=0.0,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.db.add(roadmap)

        task_entities: List[LearningRoadmapTask] = []
        completed_count = 0
        for t_data in generated["tasks"]:
            prev = preserved_states.get(t_data["task_key"])
            status_val = prev.status if prev else "not_started"
            if status_val == "completed":
                completed_count += 1
            task_entity = LearningRoadmapTask(
                id=str(uuid.uuid4()),
                roadmap_id=roadmap_id,
                candidate_id=resolved_cand,
                task_key=t_data["task_key"],
                phase_number=t_data["phase_number"],
                week_number=t_data["week_number"],
                title=t_data["title"],
                description=t_data["description"],
                skill_name=t_data["skill_name"],
                skill_category=t_data["skill_category"],
                priority=t_data["priority"],
                difficulty=t_data["difficulty"],
                estimated_minutes=t_data["estimated_minutes"],
                learning_objectives=t_data["learning_objectives"],
                instructions=t_data["instructions"],
                practical_exercise=t_data["practical_exercise"],
                completion_criteria=t_data["completion_criteria"],
                resources=t_data["resources"],
                status=status_val,
                progress_notes=prev.progress_notes if prev else None,
                started_at=prev.started_at if prev else None,
                completed_at=prev.completed_at if prev else None,
                created_at=now,
                updated_at=now,
            )
            task_entities.append(task_entity)

        if task_entities:
            roadmap.overall_progress_pct = round((completed_count / len(task_entities)) * 100.0, 1)

        self.db.add_all(task_entities)
        self.db.commit()
        self.db.refresh(roadmap)

        record_audit_event(
            self.db,
            event_type="learning_roadmap",
            action="generate_roadmap",
            actor=actor.actor,
            resource_type="learning_roadmap",
            resource_id=roadmap.id,
            details={"version": roadmap.version, "tasks": len(task_entities), "preserved": completed_count},
        )
        return self.get_roadmap_by_id(roadmap.id, actor, candidate_id=resolved_cand)

    def get_active_roadmap(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> Optional[LearningRoadmap]:
        resolved_cand = resolve_candidate_id(actor, candidate_id)
        q = (
            self.db.query(LearningRoadmap)
            .options(joinedload(LearningRoadmap.tasks))
            .filter(LearningRoadmap.is_active.is_(True))
        )
        if candidate_id or actor.authenticated:
            q = q.filter(LearningRoadmap.candidate_id == resolved_cand)
        roadmap = q.order_by(LearningRoadmap.created_at.desc()).first()
        if roadmap:
            enforce_candidate_ownership(actor, roadmap.owner_actor, roadmap.candidate_id, candidate_id)
        return roadmap

    def get_roadmap_by_id(
        self,
        roadmap_id: str,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> LearningRoadmap:
        roadmap = (
            self.db.query(LearningRoadmap)
            .options(joinedload(LearningRoadmap.tasks))
            .filter(LearningRoadmap.id == roadmap_id)
            .first()
        )
        if not roadmap:
            raise ValueError(f"Learning Roadmap '{roadmap_id}' not found.")
        enforce_candidate_ownership(actor, roadmap.owner_actor, roadmap.candidate_id, candidate_id)
        return roadmap

    def update_task_status(
        self,
        task_id: str,
        status_val: str,
        actor: ActorContext,
        progress_notes: Optional[str] = None,
        candidate_id: Optional[str] = None,
    ) -> LearningRoadmapTask:
        task = self.db.query(LearningRoadmapTask).filter(LearningRoadmapTask.id == task_id).first()
        if not task:
            raise ValueError(f"Roadmap task '{task_id}' not found.")
        roadmap = self.get_roadmap_by_id(task.roadmap_id, actor, candidate_id=candidate_id)

        now = datetime.now(timezone.utc)
        task.status = status_val
        if progress_notes is not None:
            task.progress_notes = progress_notes
        if status_val == "in_progress" and not task.started_at:
            task.started_at = now
        if status_val == "completed":
            if not task.started_at:
                task.started_at = now
            task.completed_at = now
        elif status_val == "not_started":
            task.completed_at = None
        task.updated_at = now

        self.db.add(task)
        self.db.flush()

        # Recompute parent roadmap progress
        all_tasks = (
            self.db.query(LearningRoadmapTask)
            .filter(LearningRoadmapTask.roadmap_id == roadmap.id)
            .all()
        )
        if all_tasks:
            done_cnt = sum(1 for t in all_tasks if t.status == "completed")
            roadmap.overall_progress_pct = round((done_cnt / len(all_tasks)) * 100.0, 1)
            roadmap.updated_at = now
            self.db.add(roadmap)

        self.db.commit()
        self.db.refresh(task)
        return task

    def get_progress(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        roadmap = self.get_active_roadmap(actor=actor, candidate_id=candidate_id)
        if not roadmap:
            raise ValueError("No active Learning Roadmap found.")

        tasks = roadmap.tasks or []
        completed = sum(1 for t in tasks if t.status == "completed")
        in_prog = sum(1 for t in tasks if t.status == "in_progress")
        not_started = sum(1 for t in tasks if t.status == "not_started")
        remaining_mins = sum(t.estimated_minutes for t in tasks if t.status != "completed")

        skill_map: Dict[str, Dict[str, Any]] = {}
        for t in tasks:
            entry = skill_map.setdefault(
                t.skill_name,
                {"skill_name": t.skill_name, "total_tasks": 0, "completed_tasks": 0, "in_progress_tasks": 0},
            )
            entry["total_tasks"] += 1
            if t.status == "completed":
                entry["completed_tasks"] += 1
            elif t.status == "in_progress":
                entry["in_progress_tasks"] += 1

        skill_progress = []
        for entry in skill_map.values():
            entry["progress_pct"] = round(
                (entry["completed_tasks"] / entry["total_tasks"]) * 100.0, 1
            ) if entry["total_tasks"] else 0.0
            skill_progress.append(entry)

        return {
            "roadmap_id": roadmap.id,
            "version": roadmap.version,
            "job_role": roadmap.job_role,
            "total_tasks": len(tasks),
            "completed_tasks": completed,
            "in_progress_tasks": in_prog,
            "not_started_tasks": not_started,
            "overall_progress_pct": roadmap.overall_progress_pct,
            "estimated_remaining_hours": round(remaining_mins / 60.0, 1),
            "skill_progress": skill_progress,
        }

    def list_history(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[LearningRoadmap], int]:
        resolved_cand = resolve_candidate_id(actor, candidate_id)
        q = self.db.query(LearningRoadmap).options(joinedload(LearningRoadmap.tasks))
        if candidate_id or actor.authenticated:
            q = q.filter(LearningRoadmap.candidate_id == resolved_cand)
        total = q.count()
        items = q.order_by(LearningRoadmap.version.desc(), LearningRoadmap.created_at.desc()).offset(offset).limit(limit).all()
        return items, total
