import json
from collections import defaultdict
from typing import Any, Dict, List, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.orm import Session

from app.api.schemas.skill_gap import SkillCategory, SkillGapItem, SkillGapLLMSynthesis
from app.core.config import settings
from app.core.logging import get_logger
from app.core.observability import track_agent_execution
from app.core.resilience import get_routed_chat_model
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.database.models.resume import ResumeJobAnalysis
from app.prompts.skill_gap import SKILL_GAP_SYSTEM_PROMPT, SKILL_GAP_USER_PROMPT

logger = get_logger(__name__)

_EXPECTED_BY_LEVEL: Dict[str, float] = {
    "entry": 55.0,
    "junior": 65.0,
    "mid": 75.0,
    "senior": 85.0,
    "lead": 90.0,
    "principal": 95.0,
}


def _categorize_skill(skill_name: str, question_type: str = "") -> SkillCategory:
    low = skill_name.lower()
    if any(k in low for k in ("communication", "clarity", "articulation", "presentation", "behavioral")):
        return "Communication Skills"
    if any(k in low for k in ("problem", "algorithm", "debugging", "reasoning", "troubleshooting", "analytical")):
        return "Problem-Solving Skills"
    if question_type.lower() == "behavioral":
        return "Communication Skills"
    if any(k in low for k in ("architecture", "system design", "leadership", "management", "erpnext", "domain")):
        return "Role-Specific Skills"
    return "Technical Skills"


class SkillGapAnalyzer:
    """Analyzes completed interview performance (and optional JD/resume context) to identify skill gaps."""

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
                agent_name="SkillGapAnalyzer",
                temperature=0.15,
                requires_structured_output=True,
            )
        except Exception:
            return None

    def analyze(
        self,
        session: InterviewSession,
        questions: List[InterviewQuestion],
        answers: List[InterviewAnswer],
        report: Optional[EvaluationReport],
        erpnext_skills: Optional[List[str]] = None,
        resume_analysis: Optional[ResumeJobAnalysis] = None,
        db: Optional[Session] = None,
    ) -> Dict[str, Any]:
        """Compute deterministic per-skill metrics and synthesize qualitative skill gap insights."""
        expected_baseline = _EXPECTED_BY_LEVEL.get((session.experience_level or "mid").lower(), 75.0)
        answer_by_qid = {a.question_id: a for a in answers}

        skill_buckets: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            "tech_scores": [],
            "comm_scores": [],
            "evidence": [],
            "strengths": [],
            "weaknesses": [],
            "recommendations": [],
            "q_types": [],
        })

        comm_scores_all: List[float] = []
        comm_strengths: List[str] = []
        comm_weaknesses: List[str] = []
        comm_notes: List[str] = []
        ps_observations: List[str] = []
        ps_scores: List[float] = []

        for q in questions:
            ans = answer_by_qid.get(q.id)
            if not ans or q.question_status == "skipped" or ans.candidate_answer == "[SKIPPED]":
                # Ensure skill is tracked as unevaluated if not answered elsewhere
                _ = skill_buckets[q.skill]
                skill_buckets[q.skill]["q_types"].append(q.question_type)
                continue

            eval_data = ans.evaluation_data or {}
            tech_eval = eval_data.get("technical_evaluation", {})
            comm_eval = eval_data.get("communication_evaluation", {})

            bucket = skill_buckets[q.skill]
            bucket["q_types"].append(q.question_type)

            if ans.technical_score is not None:
                bucket["tech_scores"].append(float(ans.technical_score) * 10.0)
            if ans.communication_score is not None:
                c100 = float(ans.communication_score) * 10.0
                bucket["comm_scores"].append(c100)
                comm_scores_all.append(c100)

            if ans.average_score is not None:
                ps_scores.append(float(ans.average_score) * 10.0)

            snippet = (ans.candidate_answer or "").strip()[:180]
            score_str = f"{ans.average_score:.1f}/10" if ans.average_score is not None else "N/A"
            bucket["evidence"].append(f"Q{q.question_index + 1} ({score_str}): \"{snippet}\"")

            for s in tech_eval.get("strengths", []):
                if s not in bucket["strengths"]:
                    bucket["strengths"].append(s)
            for w in tech_eval.get("weaknesses", []):
                if w not in bucket["weaknesses"]:
                    bucket["weaknesses"].append(w)
            for mc in tech_eval.get("missing_concepts", []):
                rec = f"Review and practice: {mc}"
                if rec not in bucket["recommendations"]:
                    bucket["recommendations"].append(rec)
            if tech_eval.get("technical_feedback"):
                bucket["recommendations"].append(tech_eval["technical_feedback"])

            for s in comm_eval.get("strengths", []):
                if s not in comm_strengths:
                    comm_strengths.append(s)
            for w in comm_eval.get("weaknesses", []):
                if w not in comm_weaknesses:
                    comm_weaknesses.append(w)
            if comm_eval.get("clarity_notes"):
                comm_notes.append(comm_eval["clarity_notes"])
            if comm_eval.get("problem_solving_observations"):
                ps_observations.append(comm_eval["problem_solving_observations"])

        # Collect resume evidence map (kept strictly separate from interview scores)
        resume_skill_map: Dict[str, Dict[str, Any]] = {}
        if resume_analysis:
            for item in (resume_analysis.matching_skills or []):
                s_name = item.get("skill", "")
                if s_name:
                    resume_skill_map[s_name.lower()] = item

        # Build SkillGapItem list
        breakdown: List[SkillGapItem] = []
        seen_lower: set[str] = set()

        for skill_name, data in skill_buckets.items():
            seen_lower.add(skill_name.lower())
            q_type = data["q_types"][0] if data["q_types"] else ""
            cat = _categorize_skill(skill_name, q_type)

            scores_pool = data["tech_scores"] if cat != "Communication Skills" else data["comm_scores"]
            if not scores_pool:
                scores_pool = data["comm_scores"]

            res_info = resume_skill_map.get(skill_name.lower())
            if scores_pool:
                current = round(sum(scores_pool) / len(scores_pool), 1)
                gap = round(max(0.0, expected_baseline - current), 1)
                basis = "directly_evaluated"
                ev_source = "both" if res_info else "interview"
                evidence = list(data["evidence"])
                if res_info:
                    evidence.append(f"[Resume context - advisory]: {res_info.get('status')} ({res_info.get('evidence', '')})")
                recs = list(dict.fromkeys(data["recommendations"]))[:4]
                if not recs and gap > 0:
                    recs.append(f"Deepen practical mastery in {skill_name} through targeted exercises.")
                breakdown.append(
                    SkillGapItem(
                        skill_name=skill_name,
                        category=cat,
                        current_proficiency=current,
                        expected_proficiency=expected_baseline,
                        gap_score=gap,
                        evaluation_basis=basis,
                        evidence_source=ev_source,
                        supporting_evidence=evidence,
                        strengths=data["strengths"][:4],
                        weaknesses=data["weaknesses"][:4],
                        recommendations=recs,
                    )
                )
            else:
                # Unevaluated in interview (e.g. skipped question)
                evidence = ["Question was skipped or not answered in the interview; no interview score assigned."]
                ev_source = "resume" if res_info else "none"
                if res_info:
                    evidence.append(f"[Resume context - unverified in interview]: {res_info.get('status')}")
                breakdown.append(
                    SkillGapItem(
                        skill_name=skill_name,
                        category=cat,
                        current_proficiency=None,
                        expected_proficiency=expected_baseline,
                        gap_score=None,
                        evaluation_basis="unevaluated",
                        evidence_source=ev_source,
                        supporting_evidence=evidence,
                        strengths=[],
                        weaknesses=["Not evaluated during the interview."],
                        recommendations=[f"Complete a practice question on {skill_name} to establish baseline proficiency."],
                    )
                )

        # Add Communication & Problem-Solving cross-cutting skills if answered questions exist
        if comm_scores_all and "communication & clarity" not in seen_lower:
            c_avg = round(sum(comm_scores_all) / len(comm_scores_all), 1)
            breakdown.append(
                SkillGapItem(
                    skill_name="Communication & Clarity",
                    category="Communication Skills",
                    current_proficiency=c_avg,
                    expected_proficiency=expected_baseline,
                    gap_score=round(max(0.0, expected_baseline - c_avg), 1),
                    evaluation_basis="directly_evaluated",
                    evidence_source="interview",
                    supporting_evidence=comm_notes[:3] or ["Derived from per-answer communication evaluations."],
                    strengths=comm_strengths[:4],
                    weaknesses=comm_weaknesses[:4],
                    recommendations=(
                        ["Use structured frameworks (e.g., STAR or Problem-Approach-Result) for clearer responses."]
                        if c_avg < expected_baseline
                        else ["Maintain clear, concise technical articulation."]
                    ),
                )
            )
            seen_lower.add("communication & clarity")

        if ps_scores and "structured problem solving" not in seen_lower:
            ps_avg = round(sum(ps_scores) / len(ps_scores), 1)
            breakdown.append(
                SkillGapItem(
                    skill_name="Structured Problem Solving",
                    category="Problem-Solving Skills",
                    current_proficiency=ps_avg,
                    expected_proficiency=expected_baseline,
                    gap_score=round(max(0.0, expected_baseline - ps_avg), 1),
                    evaluation_basis="inferred",
                    evidence_source="interview",
                    supporting_evidence=ps_observations[:3] or ["Inferred from answer structure and technical depth."],
                    strengths=comm_strengths[:2],
                    weaknesses=comm_weaknesses[:2],
                    recommendations=(
                        ["Practice breaking down ambiguous problems into constraints, trade-offs, and edge cases."]
                        if ps_avg < expected_baseline
                        else ["Continue articulating trade-offs and edge cases clearly."]
                    ),
                )
            )
            seen_lower.add("structured problem solving")

        # Add unevaluated role skills from plan, ERPNext Job Opening, or Resume JD
        role_skills: List[str] = []
        if session.interview_plan:
            role_skills.extend(session.interview_plan.get("target_skills", []))
        if erpnext_skills:
            role_skills.extend(erpnext_skills)
        if resume_analysis and resume_analysis.extracted_jd:
            role_skills.extend(resume_analysis.extracted_jd.get("required_skills", []))

        for r_skill in role_skills:
            if not r_skill or r_skill.lower() in seen_lower:
                continue
            seen_lower.add(r_skill.lower())
            res_info = resume_skill_map.get(r_skill.lower())
            ev = ["Required by job role/plan, but not directly tested in this interview session."]
            if res_info:
                ev.append(f"[Resume context - not interview-verified]: {res_info.get('status')}")
            breakdown.append(
                SkillGapItem(
                    skill_name=r_skill,
                    category=_categorize_skill(r_skill),
                    current_proficiency=None,
                    expected_proficiency=expected_baseline,
                    gap_score=None,
                    evaluation_basis="unevaluated",
                    evidence_source="resume" if res_info else "none",
                    supporting_evidence=ev,
                    strengths=[],
                    weaknesses=[],
                    recommendations=[f"Schedule a targeted mock interview covering {r_skill}."],
                )
            )

        # Deterministic aggregate metrics
        evaluated_items = [b for b in breakdown if b.current_proficiency is not None]
        if evaluated_items:
            readiness = round(
                sum(b.current_proficiency for b in evaluated_items if b.current_proficiency is not None)
                / len(evaluated_items),
                1,
            )
        elif report and report.overall_score is not None:
            readiness = round(float(report.overall_score) * 10.0, 1)
        else:
            readiness = 0.0

        strongest = [
            {
                "skill_name": b.skill_name,
                "category": b.category,
                "current_proficiency": b.current_proficiency,
                "evaluation_basis": b.evaluation_basis,
            }
            for b in sorted(evaluated_items, key=lambda x: x.current_proficiency or 0.0, reverse=True)
            if (b.current_proficiency or 0.0) >= 70.0
        ][:5]

        weakest = [
            {
                "skill_name": b.skill_name,
                "category": b.category,
                "current_proficiency": b.current_proficiency,
                "gap_score": b.gap_score,
                "evaluation_basis": b.evaluation_basis,
            }
            for b in sorted(evaluated_items, key=lambda x: x.current_proficiency or 0.0)
            if (b.gap_score or 0.0) > 0
        ][:5]

        critical_gaps = [
            {
                "skill_name": b.skill_name,
                "category": b.category,
                "current_proficiency": b.current_proficiency,
                "expected_proficiency": b.expected_proficiency,
                "gap_score": b.gap_score,
            }
            for b in sorted(evaluated_items, key=lambda x: x.gap_score or 0.0, reverse=True)
            if (b.gap_score or 0.0) >= 20.0
        ]

        meeting_exp = [
            b.skill_name
            for b in evaluated_items
            if b.current_proficiency is not None
            and b.expected_proficiency is not None
            and b.current_proficiency >= b.expected_proficiency
        ]
        requiring_imp = [
            b.skill_name
            for b in evaluated_items
            if b.gap_score is not None and b.gap_score > 0
        ]

        summary = (
            f"Overall readiness for {session.job_role} ({session.experience_level}): {readiness}/100. "
            f"Evaluated {len(evaluated_items)} skills ({len(meeting_exp)} meeting expectations, "
            f"{len(critical_gaps)} critical gaps); {len(breakdown) - len(evaluated_items)} role skills remain unevaluated."
        )

        # Optional LLM synthesis for executive summary enrichment
        llm = self._get_llm()
        if llm is not None and evaluated_items:
            with track_agent_execution("skill_gap_analyzer", session_id=session.id, db=db) as ctx:
                try:
                    structured = llm.with_structured_output(SkillGapLLMSynthesis)
                    res = structured.invoke([
                        SystemMessage(content=SKILL_GAP_SYSTEM_PROMPT),
                        HumanMessage(
                            content=SKILL_GAP_USER_PROMPT.format(
                                job_role=session.job_role,
                                experience_level=session.experience_level,
                                expected_proficiency=expected_baseline,
                                directly_evaluated_json=json.dumps([b.model_dump() for b in evaluated_items], indent=2)[:6000],
                                unevaluated_skills_json=json.dumps(
                                    [b.skill_name for b in breakdown if b.evaluation_basis == "unevaluated"]
                                ),
                                comm_observations="; ".join(comm_notes[:4]) or "None",
                                resume_evidence_json=json.dumps(resume_skill_map, indent=2)[:2000],
                            )
                        ),
                    ])
                    if isinstance(res, SkillGapLLMSynthesis) and res.summary:
                        summary = res.summary
                except Exception as exc:
                    ctx["status"] = "fallback"
                    logger.warning(f"LLM skill gap synthesis failed, using deterministic summary: {exc}")

        return {
            "overall_readiness_score": readiness,
            "skill_breakdown": [b.model_dump() for b in breakdown],
            "strongest_skills": strongest,
            "weakest_skills": weakest,
            "critical_skill_gaps": critical_gaps,
            "skills_meeting_expectations": meeting_exp,
            "skills_requiring_improvement": requiring_imp,
            "summary": summary,
        }
