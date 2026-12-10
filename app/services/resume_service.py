import hashlib
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import httpx
from sqlalchemy.orm import Session

from app.agents.resume_analyzer import PromptInjectionError, ResumeAnalyzer
from app.api.schemas.resume import (
    JobDescriptionExtracted,
    ResumeAnalyzeRequest,
    ResumeProfileExtracted,
)
from app.core.logging import get_logger
from app.core.security import ActorContext, enforce_candidate_ownership, record_audit_event, resolve_candidate_id
from app.database.models.resume import Resume, ResumeJobAnalysis
from app.integrations.erpnext.client import ERPNextClient, ERPNextError
from app.services.interview_service import ERPNextUnavailableError, InvalidJobOpeningError
from app.services.job_profile_service import build_rich_job_profile
from app.services.resume_parser import (
    delete_stored_resume_file,
    parse_and_store_resume,
)

logger = get_logger(__name__)


def _strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", raw or "")).strip()


class ResumeService:
    """Service layer for Resume upload, parsing, JD matching, and comparison."""

    def __init__(
        self,
        db: Session,
        analyzer: Optional[ResumeAnalyzer] = None,
        erpnext_client: Optional[ERPNextClient] = None,
    ):
        self.db = db
        self.analyzer = analyzer or ResumeAnalyzer()
        self.erpnext_client = erpnext_client

    def upload_resume(
        self,
        filename: str,
        content: bytes,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
        candidate_name: Optional[str] = None,
    ) -> Resume:
        resolved_cand = resolve_candidate_id(actor, candidate_id)
        parsed = parse_and_store_resume(filename=filename, content=content)

        # Check idempotency: same candidate + same file sha256
        existing = (
            self.db.query(Resume)
            .filter(
                Resume.candidate_id == resolved_cand,
                Resume.sha256_hash == parsed.sha256_hash,
            )
            .order_by(Resume.created_at.desc())
            .first()
        )
        if existing:
            delete_stored_resume_file(parsed.storage_path)
            return existing

        try:
            profile = self.analyzer.extract_resume_profile(parsed.extracted_text, db=self.db)
        except PromptInjectionError:
            delete_stored_resume_file(parsed.storage_path)
            raise

        resume = Resume(
            id=str(uuid.uuid4()),
            candidate_id=resolved_cand,
            candidate_name=candidate_name or actor.actor,
            owner_actor=actor.actor,
            original_filename=parsed.original_filename,
            stored_filename=parsed.stored_filename,
            storage_path=parsed.storage_path,
            content_type=parsed.content_type,
            file_size_bytes=parsed.file_size_bytes,
            sha256_hash=parsed.sha256_hash,
            extracted_text=parsed.extracted_text,
            parsed_profile=profile.model_dump(),
            extraction_status="parsed",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self.db.add(resume)
        self.db.commit()
        self.db.refresh(resume)

        record_audit_event(
            self.db,
            event_type="resume",
            action="upload_resume",
            actor=actor.actor,
            resource_type="resume",
            resource_id=resume.id,
            details={"filename": resume.original_filename, "size_bytes": resume.file_size_bytes},
        )
        return resume

    def list_resumes(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[Resume], int]:
        from app.core.security import Role
        resolved_cand = resolve_candidate_id(actor, candidate_id)
        q = self.db.query(Resume)
        if candidate_id or actor.authenticated or actor.role == Role.CANDIDATE:
            q = q.filter(Resume.candidate_id == resolved_cand)
        total = q.count()
        items = q.order_by(Resume.created_at.desc()).offset(offset).limit(limit).all()
        return items, total

    def get_resume(
        self,
        resume_id: str,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> Resume:
        clean_id = (resume_id or "").strip()
        if not clean_id:
            raise ValueError("Resume not found.")
        resume = self.db.query(Resume).filter(Resume.id == clean_id).first()
        if not resume:
            raise ValueError(f"Resume '{clean_id}' not found.")
        enforce_candidate_ownership(
            actor=actor,
            owner_actor=resume.owner_actor,
            record_candidate_id=resume.candidate_id,
            requested_candidate_id=candidate_id,
        )
        return resume

    def delete_resume(
        self,
        resume_id: str,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> None:
        resume = self.get_resume(resume_id, actor, candidate_id=candidate_id)
        storage_path = resume.storage_path
        self.db.delete(resume)
        self.db.commit()
        delete_stored_resume_file(storage_path)
        record_audit_event(
            self.db,
            event_type="resume",
            action="delete_resume",
            actor=actor.actor,
            resource_type="resume",
            resource_id=resume_id,
        )

    def _resolve_job_description(self, req: ResumeAnalyzeRequest) -> Tuple[str, str, str, Optional[List[str]]]:
        """Return (job_source, job_title, job_description_text, designation_skills)."""
        if req.erpnext_job_opening:
            opening_id = req.erpnext_job_opening.strip()
            client = self.erpnext_client or ERPNextClient()
            if not client.is_configured:
                raise ERPNextUnavailableError(
                    "ERPNext is not configured; provide a manual job_description instead."
                )
            try:
                opening = client.get_job_opening(opening_id)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    raise ValueError(f"ERPNext Job Opening '{opening_id}' not found.") from exc
                raise ERPNextUnavailableError(
                    f"ERPNext returned HTTP {exc.response.status_code} while loading Job Opening '{opening_id}'."
                ) from exc
            except ERPNextError as exc:
                raise ERPNextUnavailableError(
                    f"Failed to fetch ERPNext Job Opening '{opening_id}': {exc}"
                ) from exc
            except Exception as exc:
                raise ERPNextUnavailableError(
                    f"ERPNext is currently unavailable while loading Job Opening '{opening_id}'."
                ) from exc

            if not opening or str(opening.get("status") or "").strip().lower() != "open":
                raise InvalidJobOpeningError(
                    f"ERPNext Job Opening '{opening_id}' is not active/open."
                )

            skills: List[str] = []
            if opening.get("designation"):
                try:
                    skills = client.get_designation_skills(opening["designation"])
                except Exception:
                    skills = []

            profile = build_rich_job_profile(opening, designation_skills=skills)
            title = profile.job_title or profile.designation or opening_id
            parts = [f"Job Title: {title}"]
            if profile.role_overview:
                parts.append(f"Overview: {profile.role_overview}")
            if profile.experience_requirements:
                parts.append(f"Experience Requirements: {profile.experience_requirements}")
            if profile.qualifications:
                parts.append(f"Qualifications: {profile.qualifications}")
            if profile.technical_skills:
                parts.append(f"Required Technical Skills: {', '.join(profile.technical_skills)}")
            if profile.soft_skills:
                parts.append(f"Soft Skills: {', '.join(profile.soft_skills)}")
            if profile.tools:
                parts.append(f"Tools & Frameworks: {', '.join(profile.tools)}")
            if profile.responsibilities:
                parts.append("Responsibilities: " + "; ".join(profile.responsibilities))
            desc = "\n".join(parts).strip()
            combined_skills = list(dict.fromkeys(profile.technical_skills + (skills or [])))
            return "erpnext", title, desc, combined_skills

        if not req.job_description or not req.job_description.strip():
            raise ValueError("Either 'erpnext_job_opening' or 'job_description' must be provided.")
        title = (req.job_title or "Target Role").strip()
        return "manual", title, req.job_description.strip(), None

    def analyze_resume(
        self,
        resume_id: str,
        req: ResumeAnalyzeRequest,
        actor: ActorContext,
    ) -> ResumeJobAnalysis:
        resume = self.get_resume(resume_id, actor, candidate_id=req.candidate_id)
        job_source, job_title, jd_text, designation_skills = self._resolve_job_description(req)
        jd_hash = hashlib.sha256(f"{job_title}::{jd_text}".encode("utf-8")).hexdigest()

        if not req.force_reanalyze:
            existing = (
                self.db.query(ResumeJobAnalysis)
                .filter(
                    ResumeJobAnalysis.resume_id == resume.id,
                    ResumeJobAnalysis.job_description_hash == jd_hash,
                    ResumeJobAnalysis.erpnext_job_opening == req.erpnext_job_opening,
                )
                .order_by(ResumeJobAnalysis.created_at.desc())
                .first()
            )
            if existing:
                return existing

        profile = ResumeProfileExtracted.model_validate(resume.parsed_profile or {})
        jd_extracted: JobDescriptionExtracted = self.analyzer.extract_job_description(
            job_description=jd_text,
            job_title_hint=job_title,
            db=self.db,
        )
        if designation_skills:
            existing_lower = {s.lower() for s in jd_extracted.required_skills}
            for s in designation_skills:
                if s.lower() not in existing_lower:
                    jd_extracted.required_skills.append(s)

        llm_match, scores = self.analyzer.analyze_match(
            resume_text=resume.extracted_text,
            resume_profile=profile,
            jd_extracted=jd_extracted,
            db=self.db,
        )

        analysis = ResumeJobAnalysis(
            id=str(uuid.uuid4()),
            resume_id=resume.id,
            candidate_id=resume.candidate_id,
            owner_actor=resume.owner_actor,
            job_source=job_source,
            erpnext_job_opening=req.erpnext_job_opening,
            job_title=jd_extracted.job_title or job_title,
            job_description_text=jd_text,
            job_description_hash=jd_hash,
            extracted_jd=jd_extracted.model_dump(),
            overall_match_score=scores["overall_match_score"],
            required_skills_match_score=scores["required_skills_match_score"],
            preferred_skills_match_score=scores["preferred_skills_match_score"],
            experience_match_score=scores["experience_match_score"],
            education_match_score=scores["education_match_score"],
            project_match_score=scores["project_match_score"],
            matching_skills=[m.model_dump() for m in llm_match.matching_skills],
            missing_requirements=[m.model_dump() for m in llm_match.missing_requirements],
            weakly_evidenced_skills=[m.model_dump() for m in llm_match.weakly_evidenced_skills],
            experience_comparison=llm_match.experience_comparison,
            education_comparison=llm_match.education_comparison,
            relevant_projects=llm_match.relevant_projects,
            keywords_found=llm_match.keywords_found,
            strengths=llm_match.strengths,
            weaknesses=llm_match.weaknesses,
            resume_suggestions=[s.model_dump() for s in llm_match.resume_suggestions],
            role_prep_recommendations=llm_match.role_prep_recommendations,
            match_summary=llm_match.match_summary,
            scoring_rubric=scores["scoring_rubric"],
            created_at=datetime.now(timezone.utc),
        )
        self.db.add(analysis)
        self.db.commit()
        self.db.refresh(analysis)

        record_audit_event(
            self.db,
            event_type="resume_analysis",
            action="analyze_resume",
            actor=actor.actor,
            resource_type="resume_job_analysis",
            resource_id=analysis.id,
            details={"resume_id": resume.id, "job_title": analysis.job_title, "score": analysis.overall_match_score},
        )
        return analysis

    def list_analyses(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
        resume_id: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[ResumeJobAnalysis], int]:
        resolved_cand = resolve_candidate_id(actor, candidate_id)
        q = self.db.query(ResumeJobAnalysis)
        if candidate_id or actor.authenticated:
            q = q.filter(ResumeJobAnalysis.candidate_id == resolved_cand)
        if resume_id:
            q = q.filter(ResumeJobAnalysis.resume_id == resume_id)
        total = q.count()
        items = q.order_by(ResumeJobAnalysis.created_at.desc()).offset(offset).limit(limit).all()
        return items, total

    def get_analysis(
        self,
        analysis_id: str,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> ResumeJobAnalysis:
        analysis = self.db.query(ResumeJobAnalysis).filter(ResumeJobAnalysis.id == analysis_id).first()
        if not analysis:
            raise ValueError(f"Resume analysis '{analysis_id}' not found.")
        enforce_candidate_ownership(
            actor=actor,
            owner_actor=analysis.owner_actor,
            record_candidate_id=analysis.candidate_id,
            requested_candidate_id=candidate_id,
        )
        return analysis

    def delete_analysis(
        self,
        analysis_id: str,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> None:
        analysis = self.get_analysis(analysis_id, actor, candidate_id=candidate_id)
        self.db.delete(analysis)
        self.db.commit()

    def compare_analyses(
        self,
        analysis_ids: List[str],
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        records: List[ResumeJobAnalysis] = []
        for aid in analysis_ids:
            records.append(self.get_analysis(aid, actor, candidate_id=candidate_id))

        comparisons = []
        for rec in records:
            comparisons.append({
                "analysis_id": rec.id,
                "resume_id": rec.resume_id,
                "job_title": rec.job_title,
                "job_source": rec.job_source,
                "erpnext_job_opening": rec.erpnext_job_opening,
                "overall_match_score": rec.overall_match_score,
                "required_skills_match_score": rec.required_skills_match_score,
                "preferred_skills_match_score": rec.preferred_skills_match_score,
                "experience_match_score": rec.experience_match_score,
                "missing_count": len(rec.missing_requirements or []),
                "matched_count": sum(
                    1 for m in (rec.matching_skills or []) if m.get("status") == "explicitly_present"
                ),
                "created_at": rec.created_at,
            })

        best = max(comparisons, key=lambda c: c["overall_match_score"]) if comparisons else None
        resume_ids = {r.resume_id for r in records}
        return {
            "resume_id": next(iter(resume_ids)) if len(resume_ids) == 1 else None,
            "comparisons": comparisons,
            "best_match_analysis_id": best["analysis_id"] if best else None,
            "summary": (
                f"Compared {len(comparisons)} job matches. Highest match: '{best['job_title']}' "
                f"({best['overall_match_score']}%)."
                if best
                else "No analyses to compare."
            ),
        }
