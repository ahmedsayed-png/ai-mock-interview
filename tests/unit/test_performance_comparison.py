import uuid
from datetime import datetime, timedelta, timezone
import pytest

from app.core.security import ActorContext, Role
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.services.performance_comparison_service import PerformanceComparisonService


def _create_completed_session(
    db_session,
    candidate_email: str,
    job_role: str,
    interview_type: str,
    overall: float,
    tech: float,
    comm: float,
    skill: str,
    skill_score: float,
    weaknesses: list[str],
    days_ago: int = 0,
) -> InterviewSession:
    dt = datetime.now(timezone.utc) - timedelta(days=days_ago)
    sess = InterviewSession(
        id=str(uuid.uuid4()),
        candidate_name="Alice",
        candidate_email=candidate_email,
        job_role=job_role,
        experience_level="mid",
        interview_type=interview_type,
        number_of_questions=1,
        interview_status="completed",
        created_at=dt,
        completed_at=dt,
    )
    db_session.add(sess)
    db_session.flush()
    q = InterviewQuestion(
        id=str(uuid.uuid4()),
        session_id=sess.id,
        question_index=0,
        question_text=f"Question about {skill}",
        skill=skill,
        difficulty="medium",
        question_type=interview_type,
        question_status="answered",
    )
    db_session.add(q)
    db_session.flush()
    a = InterviewAnswer(
        id=str(uuid.uuid4()),
        session_id=sess.id,
        question_id=q.id,
        candidate_answer="Detailed answer",
        technical_score=skill_score,
        communication_score=comm,
        average_score=skill_score,
        answer_status="evaluated",
    )
    db_session.add(a)
    rep = EvaluationReport(
        id=str(uuid.uuid4()),
        session_id=sess.id,
        overall_score=overall,
        technical_score=tech,
        communication_score=comm,
        strengths=["Clear explanation"],
        weaknesses=weaknesses,
        recommendations=["Keep practicing"],
    )
    db_session.add(rep)
    db_session.commit()
    return sess


def test_empty_historical_data(db_session):
    actor = ActorContext(actor="nobody@example.com", role=Role.CANDIDATE, authenticated=True)
    svc = PerformanceComparisonService(db_session)
    trends = svc.get_trends(actor=actor)
    assert trends["total_completed_interviews"] == 0
    assert trends["has_sufficient_data"] is False
    assert trends["trend_points"] == []


def test_comparison_across_sessions_and_incompatibility_warnings(db_session):
    actor = ActorContext(actor="alice@example.com", role=Role.CANDIDATE, authenticated=True)
    s1 = _create_completed_session(
        db_session,
        candidate_email="alice@example.com",
        job_role="Python Engineer",
        interview_type="technical",
        overall=6.0,
        tech=6.0,
        comm=6.0,
        skill="Python",
        skill_score=6.0,
        weaknesses=["Missed async edge cases"],
        days_ago=5,
    )
    s2 = _create_completed_session(
        db_session,
        candidate_email="alice@example.com",
        job_role="Python Engineer",
        interview_type="technical",
        overall=8.2,
        tech=8.5,
        comm=7.9,
        skill="Python",
        skill_score=8.5,
        weaknesses=["Missed async edge cases"],
        days_ago=1,
    )
    s3_diff = _create_completed_session(
        db_session,
        candidate_email="alice@example.com",
        job_role="Frontend Engineer",
        interview_type="behavioral",
        overall=7.0,
        tech=7.0,
        comm=7.0,
        skill="React",
        skill_score=7.0,
        weaknesses=[],
        days_ago=0,
    )

    svc = PerformanceComparisonService(db_session)
    trends = svc.get_trends(actor=actor)
    assert trends["total_completed_interviews"] == 3
    assert trends["has_sufficient_data"] is True
    assert any(sk["skill"] == "Python" and sk["delta"] == 2.5 for sk in trends["improved_skills"])
    assert any(w["weakness"] == "Missed async edge cases" and w["count"] == 2 for w in trends["repeated_weaknesses"])

    # Comparable comparison
    comp_ok = svc.compare_interviews([s1.id, s2.id], actor=actor)
    assert comp_ok["is_directly_comparable"] is True
    assert comp_ok["score_deltas"]["overall_delta"] == 2.2

    # Incompatible comparison (different role & interview type)
    comp_diff = svc.compare_interviews([s1.id, s3_diff.id], actor=actor)
    assert comp_diff["is_directly_comparable"] is False
    assert len(comp_diff["comparability_warnings"]) >= 2

    # Non-completed interview rejected
    planned = InterviewSession(
        id=str(uuid.uuid4()),
        candidate_name="Alice",
        candidate_email="alice@example.com",
        job_role="Python Engineer",
        experience_level="mid",
        interview_type="technical",
        number_of_questions=1,
        interview_status="planned",
    )
    db_session.add(planned)
    db_session.commit()
    with pytest.raises(ValueError, match="Only completed interviews"):
        svc.compare_interviews([s1.id, planned.id], actor=actor)
