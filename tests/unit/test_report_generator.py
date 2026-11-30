from unittest.mock import MagicMock
from app.agents.report_generator import ReportGenerator
from app.api.schemas.evaluation import FinalReportStructured


def test_report_generator_score_calculation():
    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured
    mock_structured.invoke.return_value = FinalReportStructured(
        summary="Candidate showed strong proficiency in backend fundamentals.",
        overall_score=8.0,
        technical_score=8.0,
        communication_score=8.0,
        problem_solving_assessment="Systematic and clear",
        strengths=["Database optimization", "Concurrency"],
        weaknesses=["Caching strategies"],
        recommendations=["Deep dive into Redis cache invalidation"],
        learning_plan={"step_1": "Read distributed cache papers"},
        suggested_revision_topics=["Redis", "Distributed Caching"],
        final_feedback="Well done!",
    )

    generator = ReportGenerator(llm=mock_llm)
    question_results = [
        {
            "question_index": 0,
            "status": "answered",
            "technical_score": 8.0,
            "communication_score": 8.0,
            "average_score": 8.0,
            "skill": "Python",
        },
        {
            "question_index": 1,
            "status": "answered",
            "technical_score": 8.0,
            "communication_score": 8.0,
            "average_score": 8.0,
            "skill": "Databases",
        },
    ]

    report = generator.generate_report(
        candidate_name="Alice",
        job_role="Senior Python Engineer",
        experience_level="senior",
        interview_type="technical",
        total_questions=2,
        question_results=question_results,
        skipped_questions=[],
    )

    assert report.overall_score == 8.0
    assert report.technical_score == 8.0
    assert report.communication_score == 8.0
    assert "Redis" in report.recommendations[0]
