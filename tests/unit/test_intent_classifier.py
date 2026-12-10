from unittest.mock import MagicMock
from app.agents.intent_classifier import IntentClassifier
from app.api.schemas.common import CandidateIntent
from app.api.schemas.evaluation import IntentClassificationResult


def test_deterministic_intent_classification():
    classifier = IntentClassifier()

    # Skip commands
    assert classifier.classify_intent("skip").intent == CandidateIntent.SKIP
    assert classifier.classify_intent("pass").intent == CandidateIntent.SKIP
    assert classifier.classify_intent("next question").intent == CandidateIntent.SKIP
    assert classifier.classify_intent("I don't know").intent == CandidateIntent.SKIP

    # Hint commands
    assert classifier.classify_intent("hint").intent == CandidateIntent.HINT
    assert classifier.classify_intent("can I get a hint").intent == CandidateIntent.HINT
    assert classifier.classify_intent("give me a hint").intent == CandidateIntent.HINT

    # End commands
    assert classifier.classify_intent("end").intent == CandidateIntent.END
    assert classifier.classify_intent("quit").intent == CandidateIntent.END
    assert classifier.classify_intent("exit").intent == CandidateIntent.END
    assert classifier.classify_intent("end interview").intent == CandidateIntent.END

    # Empty input
    assert classifier.classify_intent("   ").intent == CandidateIntent.UNCLEAR


def test_llm_intent_classification():
    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured
    mock_structured.invoke.return_value = IntentClassificationResult(
        intent=CandidateIntent.ANSWER,
        confidence=0.95,
        reasoning="Candidate is describing Python GIL mechanics.",
    )

    classifier = IntentClassifier(llm=mock_llm)
    result = classifier.classify_intent(
        candidate_message="The GIL prevents true CPU multi-threading because it locks bytecode execution.",
        current_question="What is the GIL?",
    )

    assert result.intent == CandidateIntent.ANSWER
    assert result.confidence == 0.95
    assert "GIL" in result.reasoning


def test_intent_classification_uses_bounded_recent_context_and_preserves_explicit_commands():
    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured
    mock_structured.invoke.return_value = IntentClassificationResult(
        intent=CandidateIntent.ANSWER,
        confidence=0.9,
        reasoning="Short reply answers the active follow-up question.",
    )

    classifier = IntentClassifier(llm=mock_llm)
    long_history = [{"role": "candidate", "content": f"Old turn {i}"} for i in range(10)]
    long_history.append({
        "role": "interviewer",
        "content": "Could you clarify whether you meant threading or asyncio?",
        "is_follow_up": True,
    })

    result = classifier.classify_intent(
        candidate_message="Asyncio, because it's single-threaded I/O.",
        current_question="Compare concurrency models.",
        recent_history=long_history,
    )

    assert result.intent == CandidateIntent.ANSWER
    sys_prompt = mock_structured.invoke.call_args[0][0][0].content
    assert "Could you clarify whether you meant threading or asyncio?" in sys_prompt
    # Bounded to last 6 turns: Old turn 0..4 excluded
    assert "Old turn 0" not in sys_prompt

    # Explicit SKIP and END must never be overridden by prior ANSWER history
    assert classifier.classify_intent("skip", recent_history=long_history).intent == CandidateIntent.SKIP
    assert classifier.classify_intent("end interview", recent_history=long_history).intent == CandidateIntent.END
