from app.tools.interview_tools import (
    calculate_interview_statistics,
    format_interview_history,
)


def test_calculate_interview_statistics_tool():
    result = calculate_interview_statistics.invoke({
        "technical_scores": [8.0, 9.0],
        "communication_scores": [7.0, 8.0],
        "total_planned_questions": 3,
        "skipped_count": 1,
    })

    assert result["answered_count"] == 2
    assert result["skipped_count"] == 1
    assert result["average_technical_score"] == 8.5
    assert result["average_communication_score"] == 7.5
    assert result["overall_average_score"] == 8.0
    assert result["completion_rate"] == 66.7


def test_calculate_interview_statistics_empty():
    result = calculate_interview_statistics.invoke({
        "technical_scores": [],
        "communication_scores": [],
        "total_planned_questions": 5,
        "skipped_count": 0,
    })

    assert result["answered_count"] == 0
    assert result["completion_rate"] == 0.0


def test_format_interview_history_tool():
    history = [
        {"role": "interviewer", "content": "What is Python?"},
        {"role": "candidate", "content": "A versatile programming language."},
    ]
    formatted = format_interview_history.invoke({"conversation_history": history})

    assert "[Interviewer]: What is Python?" in formatted
    assert "[Candidate]: A versatile programming language." in formatted
