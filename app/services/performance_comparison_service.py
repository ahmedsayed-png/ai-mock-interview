from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session, joinedload

from app.core.security import ActorContext, enforce_candidate_ownership, resolve_candidate_id
from app.database.models.interview_session import InterviewSession


def _compute_session_skill_scores(session: InterviewSession) -> Dict[str, float]:
    q_by_id = {q.id: q for q in (session.questions or [])}
    buckets: Dict[str, List[float]] = defaultdict(list)
    for ans in (session.answers or []):
        q = q_by_id.get(ans.question_id)
        if not q or q.question_status == "skipped" or ans.candidate_answer == "[SKIPPED]":
            continue
        if ans.average_score is not None:
            buckets[q.skill].append(float(ans.average_score))
    return {skill: round(sum(vals) / len(vals), 2) for skill, vals in buckets.items() if vals}


def _to_summary(session: InterviewSession) -> Dict[str, Any]:
    report = session.report
    return {
        "session_id": session.id,
        "candidate_name": session.candidate_name,
        "candidate_email": session.candidate_email,
        "job_role": session.job_role,
        "experience_level": session.experience_level,
        "interview_type": session.interview_type,
        "completed_at": session.completed_at,
        "created_at": session.created_at,
        "overall_score": report.overall_score if report else None,
        "technical_score": report.technical_score if report else None,
        "communication_score": report.communication_score if report else None,
        "evaluated_skills": _compute_session_skill_scores(session),
        "strengths": (report.strengths or []) if report else [],
        "weaknesses": (report.weaknesses or []) if report else [],
    }


class PerformanceComparisonService:
    """Service for historical completed-interview trends and multi-session comparison."""

    def __init__(self, db: Session):
        self.db = db

    def _query_completed_sessions(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
        job_role: Optional[str] = None,
        interview_type: Optional[str] = None,
    ) -> List[InterviewSession]:
        q = (
            self.db.query(InterviewSession)
            .options(
                joinedload(InterviewSession.questions),
                joinedload(InterviewSession.answers),
                joinedload(InterviewSession.report),
            )
            .filter(InterviewSession.interview_status == "completed")
        )
        if actor.authenticated and actor.role.value == "candidate":
            cand = resolve_candidate_id(actor, candidate_id)
            q = q.filter(
                (InterviewSession.candidate_email == cand)
                | (InterviewSession.candidate_name.ilike(cand))
            )
        elif candidate_id:
            cand = candidate_id.strip()
            q = q.filter(
                (InterviewSession.candidate_email.ilike(cand))
                | (InterviewSession.candidate_name.ilike(f"%{cand}%"))
            )
        if job_role:
            q = q.filter(InterviewSession.job_role.ilike(f"%{job_role.strip()}%"))
        if interview_type:
            q = q.filter(InterviewSession.interview_type == interview_type.strip())

        return q.order_by(InterviewSession.completed_at.asc(), InterviewSession.created_at.asc()).all()

    def get_history(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
        job_role: Optional[str] = None,
        interview_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        sessions = self._query_completed_sessions(
            actor=actor,
            candidate_id=candidate_id,
            job_role=job_role,
            interview_type=interview_type,
        )
        items = [_to_summary(s) for s in reversed(sessions)]
        return {"items": items, "total": len(items)}

    def get_trends(
        self,
        actor: ActorContext,
        candidate_id: Optional[str] = None,
        job_role: Optional[str] = None,
        interview_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        sessions = self._query_completed_sessions(
            actor=actor,
            candidate_id=candidate_id,
            job_role=job_role,
            interview_type=interview_type,
        )
        total = len(sessions)
        if total == 0:
            return {
                "total_completed_interviews": 0,
                "has_sufficient_data": False,
                "trend_points": [],
                "skill_trends": [],
                "improved_skills": [],
                "declined_skills": [],
                "repeated_weaknesses": [],
                "summary": "No completed interviews found yet. Complete at least two interviews to track performance trends.",
            }

        trend_points: List[Dict[str, Any]] = []
        skill_history: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        weakness_counter: Counter[str] = Counter()

        for s in sessions:
            rep = s.report
            dt = s.completed_at or s.created_at
            trend_points.append({
                "session_id": s.id,
                "date": dt,
                "job_role": s.job_role,
                "interview_type": s.interview_type,
                "overall_score": rep.overall_score if rep else None,
                "technical_score": rep.technical_score if rep else None,
                "communication_score": rep.communication_score if rep else None,
            })
            skill_scores = _compute_session_skill_scores(s)
            for sk, sc in skill_scores.items():
                skill_history[sk].append({"session_id": s.id, "date": dt, "score": sc})
            if rep and rep.weaknesses:
                for w in rep.weaknesses:
                    norm = w.strip()
                    if norm:
                        weakness_counter[norm] += 1

        skill_trends: List[Dict[str, Any]] = []
        improved: List[Dict[str, Any]] = []
        declined: List[Dict[str, Any]] = []

        for sk, hist in sorted(skill_history.items()):
            first_sc = hist[0]["score"]
            last_sc = hist[-1]["score"]
            delta = round(last_sc - first_sc, 2)
            item = {
                "skill": sk,
                "first_score": first_sc,
                "latest_score": last_sc,
                "delta": delta,
                "appearances": len(hist),
                "history": hist,
            }
            skill_trends.append(item)
            if len(hist) >= 2:
                if delta >= 0.3:
                    improved.append(item)
                elif delta <= -0.3:
                    declined.append(item)

        repeated_weaknesses = [
            {"weakness": w, "count": cnt}
            for w, cnt in weakness_counter.most_common()
            if cnt >= 2
        ]

        has_sufficient = total >= 2
        summary = (
            f"Analyzed {total} completed interview(s): {len(improved)} improved skill(s), "
            f"{len(declined)} declined skill(s), and {len(repeated_weaknesses)} repeated weakness(es)."
            if has_sufficient
            else "Only 1 completed interview found. Complete a second interview to unlock trend comparisons."
        )

        return {
            "total_completed_interviews": total,
            "has_sufficient_data": has_sufficient,
            "trend_points": trend_points,
            "skill_trends": skill_trends,
            "improved_skills": improved,
            "declined_skills": declined,
            "repeated_weaknesses": repeated_weaknesses,
            "summary": summary,
        }

    def compare_interviews(
        self,
        session_ids: List[str],
        actor: ActorContext,
        candidate_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        unique_ids = list(dict.fromkeys(session_ids))
        if len(unique_ids) < 2:
            raise ValueError("Select at least two distinct completed interviews to compare.")

        sessions: List[InterviewSession] = []
        for sid in unique_ids:
            sess = (
                self.db.query(InterviewSession)
                .options(
                    joinedload(InterviewSession.questions),
                    joinedload(InterviewSession.answers),
                    joinedload(InterviewSession.report),
                )
                .filter(InterviewSession.id == sid)
                .first()
            )
            if not sess:
                raise ValueError(f"Interview session '{sid}' not found.")
            enforce_candidate_ownership(
                actor=actor,
                owner_actor=sess.candidate_email or sess.candidate_name,
                record_candidate_id=sess.candidate_email or sess.candidate_name,
                requested_candidate_id=candidate_id,
            )
            if sess.interview_status != "completed":
                raise ValueError(
                    f"Only completed interviews can be compared (session '{sid}' has status '{sess.interview_status}')."
                )
            sessions.append(sess)

        sessions.sort(key=lambda s: s.completed_at or s.created_at)
        summaries = [_to_summary(s) for s in sessions]

        # Comparability checks
        warnings: List[str] = []
        roles = {s.job_role.strip().lower() for s in sessions}
        types = {s.interview_type.strip().lower() for s in sessions}
        levels = {s.experience_level.strip().lower() for s in sessions}
        if len(roles) > 1:
            warnings.append(
                f"Interviews target different job roles ({', '.join(s.job_role for s in sessions)}); "
                "overall score comparisons may not reflect directapples-to-apples progression."
            )
        if len(types) > 1:
            warnings.append(
                f"Interviews use different interview types ({', '.join(s.interview_type for s in sessions)}); "
                "technical vs behavioral weighting differs."
            )
        if len(levels) > 1:
            warnings.append(
                f"Interviews target different experience levels ({', '.join(s.experience_level for s in sessions)})."
            )

        # Score deltas (latest - earliest)
        first_s, last_s = summaries[0], summaries[-1]
        def _delta(key: str) -> Optional[float]:
            a, b = first_s.get(key), last_s.get(key)
            if a is None or b is None:
                return None
            return round(float(b) - float(a), 2)

        score_deltas = {
            "overall_delta": _delta("overall_score"),
            "technical_delta": _delta("technical_score"),
            "communication_delta": _delta("communication_score"),
        }

        # Skill-level comparison
        all_skills = sorted({sk for sm in summaries for sk in sm["evaluated_skills"].keys()})
        skill_comparison: List[Dict[str, Any]] = []
        overlapping_skills = 0
        for sk in all_skills:
            per_session = {sm["session_id"]: sm["evaluated_skills"].get(sk) for sm in summaries}
            present_vals = [v for v in per_session.values() if v is not None]
            if len(present_vals) >= 2:
                overlapping_skills += 1
            delta = round(present_vals[-1] - present_vals[0], 2) if len(present_vals) >= 2 else None
            skill_comparison.append({
                "skill": sk,
                "scores_by_session": per_session,
                "delta": delta,
                "comparable": len(present_vals) >= 2,
            })

        if all_skills and overlapping_skills == 0:
            warnings.append("No overlapping evaluated skills found across the selected interviews.")

        # Question-level comparison for matching skills
        q_comparison: List[Dict[str, Any]] = []
        for sk in all_skills:
            entries = []
            for sess in sessions:
                ans_by_qid = {a.question_id: a for a in (sess.answers or [])}
                for q in (sess.questions or []):
                    if q.skill == sk:
                        a = ans_by_qid.get(q.id)
                        entries.append({
                            "session_id": sess.id,
                            "question_index": q.question_index,
                            "question_text": q.question_text,
                            "average_score": a.average_score if a else None,
                            "status": q.question_status,
                        })
            if len({e["session_id"] for e in entries}) >= 2:
                q_comparison.append({"skill": sk, "questions": entries})

        is_comparable = len(roles) == 1 and len(types) == 1 and overlapping_skills > 0
        summary = (
            f"Compared {len(summaries)} completed interviews. "
            + (
                f"Overall score change: {score_deltas['overall_delta']:+.2f}."
                if score_deltas["overall_delta"] is not None
                else "Overall score delta unavailable."
            )
            + (" Direct comparison valid." if is_comparable else " See comparability warnings.")
        )

        return {
            "sessions": summaries,
            "is_directly_comparable": is_comparable,
            "comparability_warnings": warnings,
            "score_deltas": score_deltas,
            "skill_comparison": skill_comparison,
            "question_level_comparison": q_comparison,
            "summary": summary,
        }
