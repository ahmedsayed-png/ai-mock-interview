from unittest.mock import MagicMock
from app.agents.evaluators.communication_evaluator import CommunicationEvaluator
from app.agents.evaluators.technical_evaluator import TechnicalEvaluator
from app.api.schemas.evaluation import CommunicationEvaluation, TechnicalEvaluation


def test_technical_evaluator():
    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured
    mock_structured.invoke.return_value = TechnicalEvaluation(
        score=8.5,
        strengths=["Clear explanation of bytecode lock", "Accurate distinction between I/O and CPU bound"],
        weaknesses=["Did not mention subinterpreters"],
        missing_concepts=["subinterpreters in PEP 684"],
        technical_feedback="Great answer with solid technical depth.",
    )

    evaluator = TechnicalEvaluator(llm=mock_llm)
    question = {
        "question_text": "Explain Python GIL.",
        "skill": "Python",
        "difficulty": "medium",
        "expected_answer_elements": ["Locks bytecode", "CPU vs I/O"],
        "evaluation_criteria": ["Clarity and correctness"],
    }

    result = evaluator.evaluate(
        candidate_answer="The GIL is a mutex that protects Python objects from concurrent access.",
        question=question,
        job_role="Senior Python Engineer",
        experience_level="senior",
    )

    assert result.score == 8.5
    assert len(result.strengths) == 2
    assert "subinterpreters" in result.weaknesses[0]


def test_communication_evaluator():
    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured
    mock_structured.invoke.return_value = CommunicationEvaluation(
        score=9.0,
        clarity_notes="Well articulated and concise.",
        strengths=["Structured response with clear problem-solution format"],
        weaknesses=[],
        problem_solving_observations="Demonstrated systematic reasoning.",
    )

    evaluator = CommunicationEvaluator(llm=mock_llm)
    question = {"question_text": "Tell me about a time you resolved a conflict."}

    result = evaluator.evaluate(
        candidate_answer="At my previous job, we had a debate about ORM vs raw SQL. I created a benchmark...",
        question=question,
        job_role="Backend Lead",
        experience_level="lead",
        language="English",
    )

    assert result.score == 9.0
    assert "concise" in result.clarity_notes
    assert len(result.strengths) >= 1
