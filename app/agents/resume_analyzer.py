import json
import re
from typing import Any, Dict, List, Optional, Tuple
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.orm import Session

from app.api.schemas.resume import (
    JobDescriptionExtracted,
    MissingRequirementItem,
    ResumeMatchLLMResult,
    ResumeProfileExtracted,
    ResumeSuggestionItem,
    SkillMatchItem,
)
from app.core.config import settings
from app.core.logging import get_logger
from app.core.observability import track_agent_execution
from app.core.resilience import get_routed_chat_model
from app.core.security import PromptInjectionGuard
from app.prompts.resume import (
    JD_EXTRACT_SYSTEM_PROMPT,
    JD_EXTRACT_USER_PROMPT,
    RESUME_EXTRACT_SYSTEM_PROMPT,
    RESUME_EXTRACT_USER_PROMPT,
    RESUME_MATCH_SYSTEM_PROMPT,
    RESUME_MATCH_USER_PROMPT,
)

logger = get_logger(__name__)


class PromptInjectionError(ValueError):
    """Raised when high-confidence prompt injection is detected in untrusted document text."""


_COMMON_SKILLS_VOCAB = [
    "Python", "FastAPI", "Django", "Flask", "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis",
    "Docker", "Kubernetes", "AWS", "GCP", "Azure", "Terraform", "CI/CD", "Git", "Linux",
    "JavaScript", "TypeScript", "React", "Next.js", "Node.js", "Vue", "Tailwind CSS",
    "LangChain", "LangGraph", "Machine Learning", "Deep Learning", "PyTorch", "TensorFlow",
    "REST API", "GraphQL", "Microservices", "System Design", "Distributed Systems",
    "Java", "Spring Boot", "Go", "Rust", "C++", "Pytest", "Unit Testing", "Agile",
    "Communication", "Leadership", "Problem Solving", "Teamwork", "Project Management",
]


def _guard_untrusted_text(text: str, source_label: str) -> str:
    cleaned = PromptInjectionGuard.sanitize(text)
    is_suspicious, reason = PromptInjectionGuard.inspect(cleaned)
    if is_suspicious and settings.PROMPT_INJECTION_BLOCK:
        raise PromptInjectionError(
            f"Blocked suspicious instruction-like content in {source_label}: {reason}"
        )
    return cleaned


def _extract_skills_heuristic(text: str) -> List[str]:
    lower = text.lower()
    found: List[str] = []
    for skill in _COMMON_SKILLS_VOCAB:
        pattern = r"\b" + re.escape(skill.lower()) + r"\b"
        if re.search(pattern, lower):
            found.append(skill)
    return found


def compute_match_scores(
    jd: JobDescriptionExtracted,
    llm_match: ResumeMatchLLMResult,
) -> Dict[str, Any]:
    """Deterministically compute match scores using a transparent weighted rubric."""
    req_items = [m for m in llm_match.matching_skills if m.requirement_type == "required"]
    pref_items = [m for m in llm_match.matching_skills if m.requirement_type == "preferred"]

    # Include missing requirements categorized as required/preferred if not in matching_skills
    status_weight = {
        "explicitly_present": 100.0,
        "partially_demonstrated": 55.0,
        "missing": 0.0,
        "undetermined": 25.0,
    }

    if jd.required_skills:
        matched_map = {m.skill.lower(): status_weight.get(m.status, 0.0) for m in req_items}
        for m in llm_match.matching_skills:
            if m.skill.lower() not in matched_map:
                matched_map[m.skill.lower()] = status_weight.get(m.status, 0.0)
        req_scores = [matched_map.get(s.lower(), 0.0) for s in jd.required_skills]
        req_score = round(sum(req_scores) / len(req_scores), 1)
    elif req_items:
        req_score = round(sum(status_weight.get(m.status, 0.0) for m in req_items) / len(req_items), 1)
    else:
        req_score = 100.0

    if jd.preferred_skills:
        matched_map = {m.skill.lower(): status_weight.get(m.status, 0.0) for m in llm_match.matching_skills}
        pref_scores = [matched_map.get(s.lower(), 0.0) for s in jd.preferred_skills]
        pref_score = round(sum(pref_scores) / len(pref_scores), 1)
    elif pref_items:
        pref_score = round(sum(status_weight.get(m.status, 0.0) for m in pref_items) / len(pref_items), 1)
    else:
        pref_score = 100.0

    exp_status = str(llm_match.experience_comparison.get("status", "undetermined")).lower()
    exp_map = {
        "exceeds": 100.0,
        "meets": 90.0,
        "partially_meets": 60.0,
        "below": 30.0,
        "not_specified": 80.0,
        "undetermined": 50.0,
    }
    exp_score = exp_map.get(exp_status, 60.0)

    edu_score: Optional[float] = None
    if jd.education_requirements:
        edu_status = str(llm_match.education_comparison.get("status", "undetermined")).lower()
        edu_map = {
            "meets": 100.0,
            "partially_meets": 65.0,
            "missing": 25.0,
            "undetermined": 50.0,
            "not_specified": 80.0,
        }
        edu_score = edu_map.get(edu_status, 50.0)

    proj_count = len(llm_match.relevant_projects)
    project_score: Optional[float] = None
    if proj_count > 0:
        project_score = min(100.0, 50.0 + proj_count * 20.0)
    elif jd.technical_qualifications or jd.responsibilities:
        project_score = 40.0

    weights: List[Tuple[str, float, float]] = [
        ("required_skills", 0.45, req_score),
        ("experience", 0.25, exp_score),
        ("preferred_skills", 0.15, pref_score),
    ]
    if project_score is not None:
        weights.append(("relevant_projects", 0.10, project_score))
    if edu_score is not None:
        weights.append(("education", 0.05, edu_score))

    total_weight = sum(w for _, w, _ in weights)
    overall = round(sum(w * s for _, w, s in weights) / total_weight, 1) if total_weight > 0 else 0.0

    rubric = {
        "weights": {name: round(w / total_weight, 3) for name, w, _ in weights},
        "component_scores": {name: s for name, _, s in weights},
        "status_scoring": status_weight,
        "note": "Overall match score is a deterministic weighted average of component scores.",
    }

    return {
        "overall_match_score": overall,
        "required_skills_match_score": req_score,
        "preferred_skills_match_score": pref_score,
        "experience_match_score": exp_score,
        "education_match_score": edu_score,
        "project_match_score": project_score,
        "scoring_rubric": rubric,
    }


class ResumeAnalyzer:
    """AI-assisted Resume Profile Extractor, JD Extractor, and Resume-to-JD Matcher."""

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
                agent_name="ResumeAnalyzer",
                temperature=0.1,
                requires_structured_output=True,
            )
        except Exception:
            return None

    def extract_resume_profile(
        self,
        resume_text: str,
        db: Optional[Session] = None,
    ) -> ResumeProfileExtracted:
        """Extract structured candidate profile from sanitized resume text."""
        safe_text = _guard_untrusted_text(resume_text, "uploaded resume")
        llm = self._get_llm()
        if llm is not None:
            with track_agent_execution("resume_profile_extractor", db=db) as ctx:
                try:
                    structured = llm.with_structured_output(ResumeProfileExtracted)
                    res = structured.invoke([
                        SystemMessage(content=RESUME_EXTRACT_SYSTEM_PROMPT),
                        HumanMessage(content=RESUME_EXTRACT_USER_PROMPT.format(resume_text=safe_text[:18000])),
                    ])
                    if isinstance(res, ResumeProfileExtracted):
                        return res
                    if isinstance(res, dict):
                        return ResumeProfileExtracted.model_validate(res)
                except Exception as exc:
                    ctx["status"] = "fallback"
                    logger.warning(f"LLM resume extraction failed, using heuristic fallback: {exc}")

        # Deterministic heuristic fallback
        skills = _extract_skills_heuristic(safe_text)
        soft = [s for s in skills if s in ("Communication", "Leadership", "Problem Solving", "Teamwork", "Project Management")]
        tech = [s for s in skills if s not in soft]
        edu_lines = [
            {"summary": line.strip()}
            for line in safe_text.splitlines()
            if any(k in line.lower() for k in ("bachelor", "master", "b.sc", "m.sc", "ph.d", "university", "degree"))
        ][:5]
        return ResumeProfileExtracted(
            candidate_summary=safe_text[:400].replace("\n", " ").strip(),
            technical_skills=tech,
            soft_skills=soft,
            tools_and_technologies=tech,
            education=edu_lines,
        )

    def extract_job_description(
        self,
        job_description: str,
        job_title_hint: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> JobDescriptionExtracted:
        """Extract structured requirements from a job description."""
        safe_jd = _guard_untrusted_text(job_description, "job description")
        title_hint = (job_title_hint or "Target Role").strip()[:200]
        llm = self._get_llm()
        if llm is not None:
            with track_agent_execution("jd_extractor", db=db) as ctx:
                try:
                    structured = llm.with_structured_output(JobDescriptionExtracted)
                    res = structured.invoke([
                        SystemMessage(content=JD_EXTRACT_SYSTEM_PROMPT),
                        HumanMessage(
                            content=JD_EXTRACT_USER_PROMPT.format(
                                job_title=title_hint,
                                job_description=safe_jd[:15000],
                            )
                        ),
                    ])
                    if isinstance(res, JobDescriptionExtracted):
                        if job_title_hint and not res.job_title:
                            res.job_title = title_hint
                        return res
                    if isinstance(res, dict):
                        return JobDescriptionExtracted.model_validate(res)
                except Exception as exc:
                    ctx["status"] = "fallback"
                    logger.warning(f"LLM JD extraction failed, using heuristic fallback: {exc}")

        skills = _extract_skills_heuristic(safe_jd)
        return JobDescriptionExtracted(
            job_title=title_hint,
            required_skills=skills,
            preferred_skills=[],
            responsibilities=[
                line.strip("-• ").strip()
                for line in safe_jd.splitlines()
                if len(line.strip()) > 20
            ][:6],
        )

    def analyze_match(
        self,
        resume_text: str,
        resume_profile: ResumeProfileExtracted,
        jd_extracted: JobDescriptionExtracted,
        db: Optional[Session] = None,
    ) -> Tuple[ResumeMatchLLMResult, Dict[str, Any]]:
        """Perform qualitative matching + deterministic scoring."""
        safe_resume = _guard_untrusted_text(resume_text, "uploaded resume")
        llm = self._get_llm()
        llm_result: Optional[ResumeMatchLLMResult] = None

        if llm is not None:
            with track_agent_execution("resume_jd_matcher", db=db) as ctx:
                try:
                    structured = llm.with_structured_output(ResumeMatchLLMResult)
                    res = structured.invoke([
                        SystemMessage(content=RESUME_MATCH_SYSTEM_PROMPT),
                        HumanMessage(
                            content=RESUME_MATCH_USER_PROMPT.format(
                                resume_profile_json=json.dumps(resume_profile.model_dump(), indent=2)[:8000],
                                jd_json=json.dumps(jd_extracted.model_dump(), indent=2)[:5000],
                                resume_excerpt=safe_resume[:6000],
                            )
                        ),
                    ])
                    if isinstance(res, ResumeMatchLLMResult):
                        llm_result = res
                    elif isinstance(res, dict):
                        llm_result = ResumeMatchLLMResult.model_validate(res)
                except Exception as exc:
                    ctx["status"] = "fallback"
                    logger.warning(f"LLM resume-JD matching failed, using heuristic fallback: {exc}")

        if llm_result is None:
            llm_result = self._heuristic_match(safe_resume, resume_profile, jd_extracted)

        scores = compute_match_scores(jd_extracted, llm_result)
        return llm_result, scores

    def _heuristic_match(
        self,
        resume_text: str,
        profile: ResumeProfileExtracted,
        jd: JobDescriptionExtracted,
    ) -> ResumeMatchLLMResult:
        lower_resume = resume_text.lower()
        resume_skills_lower = {
            s.lower()
            for s in (profile.technical_skills + profile.soft_skills + profile.tools_and_technologies)
        }

        matching: List[SkillMatchItem] = []
        missing: List[MissingRequirementItem] = []
        weakly: List[SkillMatchItem] = []
        keywords_found: List[str] = []

        for req_type, skills_list in [("required", jd.required_skills), ("preferred", jd.preferred_skills)]:
            for skill in skills_list:
                s_low = skill.lower()
                if s_low in resume_skills_lower or re.search(r"\b" + re.escape(s_low) + r"\b", lower_resume):
                    matching.append(
                        SkillMatchItem(
                            skill=skill,
                            requirement_type=req_type,
                            status="explicitly_present",
                            evidence=f"'{skill}' appears in the uploaded resume text.",
                        )
                    )
                    keywords_found.append(skill)
                else:
                    item = SkillMatchItem(
                        skill=skill,
                        requirement_type=req_type,
                        status="missing",
                        evidence="Not explicitly mentioned in the uploaded resume.",
                    )
                    matching.append(item)
                    missing.append(
                        MissingRequirementItem(
                            requirement=skill,
                            category=f"{req_type}_skill",
                            status="missing",
                            note="Not evidenced in the resume; does not necessarily mean the candidate lacks this skill.",
                        )
                    )

        exp_status = "meets" if profile.work_experience or (profile.years_of_experience_estimate or 0) > 0 else "undetermined"
        if not jd.experience_requirements:
            exp_status = "not_specified"

        edu_status = "not_specified"
        if jd.education_requirements:
            edu_status = "meets" if profile.education else "undetermined"

        present_count = sum(1 for m in matching if m.status == "explicitly_present")
        total_checked = len(matching)

        suggestions: List[ResumeSuggestionItem] = []
        if profile.technical_skills:
            suggestions.append(
                ResumeSuggestionItem(
                    category="highlight_skill",
                    title="Highlight Verified Core Skills",
                    suggestion=f"Feature {', '.join(profile.technical_skills[:5])} prominently near the top of your resume.",
                    evidence_basis=f"Skills listed in resume: {', '.join(profile.technical_skills[:5])}",
                )
            )
        if missing:
            suggestions.append(
                ResumeSuggestionItem(
                    category="missing_keyword",
                    title="Address Missing Job Description Keywords",
                    suggestion=(
                        f"If you have genuine experience with {', '.join(m.requirement for m in missing[:4])}, "
                        "add concrete examples in your project or work descriptions."
                    ),
                    evidence_basis="Comparison against job description requirements.",
                )
            )

        return ResumeMatchLLMResult(
            matching_skills=matching,
            missing_requirements=missing,
            weakly_evidenced_skills=weakly,
            experience_comparison={
                "status": exp_status,
                "resume_experience_count": len(profile.work_experience),
                "jd_requirements": jd.experience_requirements,
            },
            education_comparison={
                "status": edu_status,
                "resume_education": profile.education,
                "jd_requirements": jd.education_requirements,
            },
            relevant_projects=profile.projects[:5],
            keywords_found=keywords_found,
            strengths=[f"Demonstrated {present_count} of {total_checked} listed job skills in resume."] if total_checked else ["Resume parsed cleanly."],
            weaknesses=[f"{len(missing)} job requirements were not evidenced in the resume."] if missing else [],
            resume_suggestions=suggestions,
            role_prep_recommendations=[
                f"Practice mock interview questions targeting {jd.job_title} core competencies.",
                *[f"Prepare concrete examples for {m.requirement}." for m in missing[:3]],
            ],
            match_summary=(
                f"Advisory match for '{jd.job_title}': {present_count} of {total_checked} tracked skills "
                "are explicitly evidenced in the resume."
            ),
        )
