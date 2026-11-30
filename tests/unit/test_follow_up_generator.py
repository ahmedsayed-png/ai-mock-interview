from unittest.mock import MagicMock
from app.agents.evaluators.follow_up_generator import FollowUpGenerator


def test_generate_follow_up():
    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = "How does this behave under high concurrency?"
    mock_llm.invoke.return_value = mock_response

    generator = FollowUpGenerator(llm=mock_llm)
    question = {"question_text": "Describe event-driven architecture."}

    follow_up = generator.generate_follow_up(
        question=question,
        candidate_answer="We use message queues.",
        target_concept="Backpressure handling",
        feedback_summary="Missed backpressure",
        job_role="Senior Architect",
        experience_level="senior",
    )

    assert "high concurrency" in follow_up


def test_generate_hint():
    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = "Consider how message brokers decouple producers from consumers."
    mock_llm.invoke.return_value = mock_response

    generator = FollowUpGenerator(llm=mock_llm)
    hint = generator.generate_hint(
        question={"question_text": "Explain message queues", "skill": "Architecture"},
        candidate_message="Can I get a hint?",
    )

    assert "message brokers" in hint


def test_generate_clarification():
    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = "Could you please elaborate on what you mean by 'it depends'?"
    mock_llm.invoke.return_value = mock_response

    generator = FollowUpGenerator(llm=mock_llm)
    clarification = generator.generate_clarification(
        question={"question_text": "SQL vs NoSQL"},
        candidate_message="it depends",
    )

    assert "elaborate" in clarification
