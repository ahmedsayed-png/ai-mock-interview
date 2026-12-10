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


def test_generate_follow_up_with_list_content_blocks():
    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = [
        {"type": "text", "text": "Part 1: How do you handle backpressure?"},
        {"type": "text", "text": "Part 2: What about dead-letter queues?"},
    ]
    mock_llm.invoke.return_value = mock_response

    generator = FollowUpGenerator(llm=mock_llm)
    follow_up = generator.generate_follow_up(
        question={"question_text": "Describe event-driven architecture."},
        candidate_answer="We use message queues.",
        target_concept="Backpressure",
        feedback_summary="Missed backpressure",
        job_role="Backend Engineer",
        experience_level="mid",
    )

    assert "Part 1: How do you handle backpressure?" in follow_up
    assert "Part 2: What about dead-letter queues?" in follow_up


def test_generate_hint_with_string_list_and_empty_fallback():
    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = ["Consider producer-consumer decoupling."]
    mock_llm.invoke.return_value = mock_response

    generator = FollowUpGenerator(llm=mock_llm)
    hint = generator.generate_hint(
        question={"question_text": "Explain queues", "skill": "Architecture"},
        candidate_message="Hint please",
    )
    assert hint == "Consider producer-consumer decoupling."

    # Empty list should safely trigger fallback
    mock_response.content = []
    fallback_hint = generator.generate_hint(
        question={"question_text": "Explain queues", "skill": "Architecture"},
        candidate_message="Hint please",
    )
    assert "Architecture" in fallback_hint


def test_generate_clarification_with_unexpected_content_and_none():
    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = None
    mock_llm.invoke.return_value = mock_response

    generator = FollowUpGenerator(llm=mock_llm)
    clarification = generator.generate_clarification(
        question={"question_text": "SQL vs NoSQL"},
        candidate_message="...",
    )
    assert "clarify or expand" in clarification
