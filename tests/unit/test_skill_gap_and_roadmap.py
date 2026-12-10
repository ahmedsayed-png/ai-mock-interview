import uuid
from datetime import datetime, timezone

from app.agents.roadmap_generator import RoadmapGenerator, get_verified_resources
from app.agents.skill_gap_analyzer import SkillGapAnalyzer
from app.core.security import ActorContext, Role
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession
from app.services.roadmap_service import RoadmapService
from app.services.skill_gap_service import SkillGapService


def test_skill_gap_does_not_invent_scores_for_unevaluated_skills():
    session = InterviewSession(
        id=str(uuid.uuid4()),
        candidate_name="Alice",
        job_role="Backend Engineer",
        experience_level="senior",
        interview_type="technical",
        number_of_questions=2,
        interview_status="completed",
        interview_plan={"target_skills": ["Python", "Kubernetes", "GraphQL"]},
    )
    q1 = InterviewQuestion(
        id="q1",
        session_id=session.id,
        question_index=0,
        question_text="Explain Python GIL.",
        skill="Python",
        difficulty="medium",
        question_type="technical",
        question_status="answered",
    )
    q2 = InterviewQuestion(
        id="q2",
        session_id=session.id,
        question_index=1,
        question_text="Explain Kubernetes pods.",
        skill="Kubernetes",
        difficulty="hard",
        question_type="technical",
        question_status="skipped",
    )
    a1 = InterviewAnswer(
        id="a1",
        session_id=session.id,
        question_id="q1",
        candidate_answer="The GIL serializes bytecode execution in CPython threads.",
        technical_score=8.0,
        communication_score=7.5,
        average_score=7.75,
        evaluation_data={
            "technical_evaluation": {"score": 8.0, "strengths": ["Accurate GIL explanation"], "weaknesses": []},
            "communication_evaluation": {"score": 7.5, "strengths": ["Clear"], "weaknesses": []},
        },
        answer_status="evaluated",
    )

    analyzer = SkillGapAnalyzer(llm=None)
    result = analyzer.analyze(
        session=session,
        questions=[q1, q2],
        answers=[a1],
        report=None,
    )

    by_name = {item["skill_name"]: item for item in result["skill_breakdown"]}
    assert by_name["Python"]["evaluation_basis"] == "directly_evaluated"
    assert by_name["Python"]["current_proficiency"] == 80.0
    assert by_name["Python"]["gap_score"] == 5.0  # senior expected = 85.0

    # Skipped and plan-only skills must remain unevaluated with null proficiency
    assert by_name["Kubernetes"]["evaluation_basis"] == "unevaluated"
    assert by_name["Kubernetes"]["current_proficiency"] is None
    assert by_name["Kubernetes"]["gap_score"] is None

    assert by_name["GraphQL"]["evaluation_basis"] == "unevaluated"
    assert by_name["GraphQL"]["current_proficiency"] is None


def test_verified_resources_never_fabricate_urls():
    py_res = get_verified_resources("Python")
    assert any(r["url"] == "https://docs.python.org/3/" for r in py_res)

    exotic_res = get_verified_resources("ObscureProprietaryFrameworkXYZ")
    assert all(r["url"] is None for r in exotic_res)
    assert all(r["title"] and r["source"] for r in exotic_res)


def test_roadmap_regeneration_preserves_completed_tasks(db_session):
    sess = InterviewSession(
        id=str(uuid.uuid4()),
        candidate_name="Alice",
        candidate_email="alice@example.com",
        job_role="Python Engineer",
        experience_level="mid",
        interview_type="technical",
        number_of_questions=1,
        interview_status="completed",
        completed_at=datetime.now(timezone.utc),
    )
    db_session.add(sess)
    q1 = InterviewQuestion(
        id=str(uuid.uuid4()),
        session_id=sess.id,
        question_index=0,
        question_text="Explain FastAPI dependency injection.",
        skill="FastAPI",
        difficulty="medium",
        question_type="technical",
        question_status="answered",
    )
    db_session.add(q1)
    db_session.flush()
    a1 = InterviewAnswer(
        id=str(uuid.uuid4()),
        session_id=sess.id,
        question_id=q1.id,
        candidate_answer="Depends() injects dependencies.",
        technical_score=5.0,
        communication_score=6.0,
        average_score=5.5,
        evaluation_data={"technical_evaluation": {"weaknesses": ["Missed yield cleanup"]}, "communication_evaluation": {}},
        answer_status="evaluated",
    )
    db_session.add(a1)
    db_session.commit()

    actor = ActorContext(actor="alice@example.com", role=Role.CANDIDATE, authenticated=True)
    sg_svc = SkillGapService(db=db_session)
    sg = sg_svc.generate_for_session(sess.id, actor=actor)

    rm_svc = RoadmapService(db=db_session, generator=RoadmapGenerator(llm=None))
    rm_v1 = rm_svc.generate_roadmap(actor=actor, skill_gap_analysis_id=sg.id, session_id=sess.id, confirmed_track_selection=True)
    assert rm_v1.version == 1
    assert len(rm_v1.tasks) >= 1

    first_task = rm_v1.tasks[0]
    rm_svc.update_task_status(first_task.id, "completed", actor=actor, progress_notes="Done!")

    # Regenerate after a new interview; completed task must be preserved!
    rm_v2 = rm_svc.generate_roadmap(actor=actor, skill_gap_analysis_id=sg.id, session_id=sess.id, regenerate=True, confirmed_track_selection=True)
    assert rm_v2.version == 2
    matching_v2_task = next(t for t in rm_v2.tasks if t.task_key == first_task.task_key)
    assert matching_v2_task.status == "completed"
    assert matching_v2_task.progress_notes == "Done!"
    assert rm_v2.overall_progress_pct > 0
