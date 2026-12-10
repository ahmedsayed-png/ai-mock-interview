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


def test_technical_evaluator_with_follow_up_context():
    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured
    mock_structured.invoke.return_value = TechnicalEvaluation(
        score=8.5,
        strengths=["Explained hashability for dict keys"],
        weaknesses=[],
        missing_concepts=[],
        technical_feedback="Cumulative understanding demonstrated.",
    )

    evaluator = TechnicalEvaluator(llm=mock_llm)
    question = {
        "question_index": 0,
        "question_text": "Compare Python lists and tuples.",
        "skill": "Python",
        "difficulty": "junior",
        "expected_answer_elements": ["Mutability", "Hashability"],
        "evaluation_criteria": ["Accuracy"],
    }

    result = evaluator.evaluate(
        candidate_answer="Tuples with hashable items can be dict keys.",
        question=question,
        job_role="Python Engineer",
        experience_level="junior",
        active_follow_up_question="How does immutability affect dictionary keys?",
        previous_answers=["Lists are mutable and tuples are immutable."],
        recent_history=[
            {"role": "interviewer", "content": f"Turn {i}"} for i in range(10)
        ],
    )

    assert result.score == 8.5
    sent_messages = mock_structured.invoke.call_args[0][0]
    sys_prompt = sent_messages[0].content
    assert "Active Follow-Up Question: How does immutability affect dictionary keys?" in sys_prompt
    assert "Lists are mutable and tuples are immutable." in sys_prompt
    assert "Do NOT penalize" in sys_prompt
    # Bounded to last 6 turns (Turn 4..9 present, Turn 0..3 excluded)
    assert "Turn 9" in sys_prompt
    assert "Turn 0" not in sys_prompt


def test_communication_evaluator_follow_up_context_independent():
    mock_llm = MagicMock()
    mock_structured = MagicMock()
    mock_llm.with_structured_output.return_value = mock_structured
    mock_structured.invoke.return_value = CommunicationEvaluation(
        score=8.0,
        clarity_notes="Direct and clear follow-up response.",
        strengths=["Concise"],
        weaknesses=[],
        problem_solving_observations="Addressed the follow-up directly.",
    )

    evaluator = CommunicationEvaluator(llm=mock_llm)
    result = evaluator.evaluate(
        candidate_answer="Tuples are hashable so they work as keys.",
        question={"question_index": 0, "question_text": "Compare lists and tuples."},
        job_role="Python Engineer",
        experience_level="junior",
        active_follow_up_question="How does immutability affect dictionary keys?",
        recent_history=[{"role": "interviewer", "content": "How does immutability affect dictionary keys?", "is_follow_up": True}],
    )

    assert result.score == 8.0
    sent_messages = mock_structured.invoke.call_args[0][0]
    sys_prompt = sent_messages[0].content
    assert "Focused Follow-Up Response" in sys_prompt
    assert "do NOT require" in sys_prompt
