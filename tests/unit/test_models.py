import uuid
from sqlalchemy.orm import Session
from app.database.models.evaluation_report import EvaluationReport
from app.database.models.interview_answer import InterviewAnswer
from app.database.models.interview_question import InterviewQuestion
from app.database.models.interview_session import InterviewSession


def test_interview_session_creation(db_session: Session):
    session = InterviewSession(
        candidate_name="Bob Smith",
        job_role="DevOps Engineer",
        experience_level="senior",
        interview_type="technical",
        language="English",
        number_of_questions=4,
        interview_status="planned",
    )
    db_session.add(session)
    db_session.commit()
    db_session.refresh(session)

    assert session.id is not None
    assert session.candidate_name == "Bob Smith"
    assert session.interview_status == "planned"
    assert session.created_at is not None


def test_session_question_relationship_and_cascade(db_session: Session):
    session = InterviewSession(
        candidate_name="Charlie Brown",
        job_role="Data Scientist",
        experience_level="mid",
        interview_type="mixed",
        language="English",
        number_of_questions=2,
    )
    db_session.add(session)
    db_session.commit()

    q1 = InterviewQuestion(
        session_id=session.id,
        question_index=0,
        question_text="What is gradient descent?",
        skill="Machine Learning",
        difficulty="easy",
        question_type="technical",
        expected_answer_elements=["Optimization algorithm", "Loss function minimization"],
        evaluation_criteria=["Clarity", "Mathematical intuition"],
    )
    q2 = InterviewQuestion(
        session_id=session.id,
        question_index=1,
        question_text="Describe how you handle missing data.",
        skill="Data Preprocessing",
        difficulty="medium",
        question_type="technical",
        expected_answer_elements=["Imputation", "Dropping rows", "Forward fill"],
        evaluation_criteria=["Completeness", "Trade-offs"],
    )
    db_session.add_all([q1, q2])
    db_session.commit()

    retrieved = db_session.query(InterviewSession).filter_by(id=session.id).first()
    assert len(retrieved.questions) == 2
    assert retrieved.questions[0].question_index == 0

    # Test cascade delete
    db_session.delete(retrieved)
    db_session.commit()

    questions = db_session.query(InterviewQuestion).filter_by(session_id=session.id).all()
    assert len(questions) == 0


def test_evaluation_report_relationship(db_session: Session):
    session = InterviewSession(
        candidate_name="Dana Scully",
        job_role="Forensic Analyst",
        experience_level="lead",
        interview_type="technical",
        language="English",
        number_of_questions=1,
    )
    db_session.add(session)
    db_session.commit()

    report = EvaluationReport(
        session_id=session.id,
        overall_score=8.5,
        technical_score=9.0,
        communication_score=8.0,
        strengths=["Analytical rigor", "Attention to detail"],
        weaknesses=["Overthinking basic scenarios"],
        recommendations=["Be more concise in initial answer"],
        learning_plan={"module_1": "Executive communication"},
        full_report="Excellent technical acumen with room for crisper communication.",
    )
    db_session.add(report)
    db_session.commit()

    retrieved = db_session.query(InterviewSession).filter_by(id=session.id).first()
    assert retrieved.report is not None
    assert retrieved.report.overall_score == 8.5
    assert "Analytical rigor" in retrieved.report.strengths
