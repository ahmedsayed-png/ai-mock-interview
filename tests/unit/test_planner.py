from unittest.mock import MagicMock
import pytest
from app.agents.planner import InterviewPlanner, PlannerError
from app.api.schemas.interview import InterviewCreateRequest, InterviewPlan


class MockStructuredLLM:
    """Mock for LangChain LLM supporting structured output."""

    def __init__(self, return_value=None, side_effect=None):
        self.return_value = return_value
        self.side_effect = side_effect
        self.invocations = []

    def with_structured_output(self, schema):
        mock_runnable = MagicMock()
        if self.side_effect:
            mock_runnable.invoke.side_effect = self.side_effect
        else:
            mock_runnable.invoke.return_value = self.return_value
        return mock_runnable


def test_planner_successful_generation(
    sample_create_request: InterviewCreateRequest,
    sample_interview_plan: InterviewPlan,
):
    mock_llm = MockStructuredLLM(return_value=sample_interview_plan)
    planner = InterviewPlanner(llm=mock_llm, max_retries=2)

    plan = planner.plan_interview(sample_create_request)

    assert isinstance(plan, InterviewPlan)
    assert len(plan.questions) == 3
    assert plan.questions[0].question_index == 0
    assert plan.questions[1].question_index == 1
    assert plan.questions[2].question_index == 2
    assert plan.summary is not None


def test_planner_retries_and_raises_planner_error(sample_create_request: InterviewCreateRequest):
    mock_llm = MockStructuredLLM(side_effect=RuntimeError("Google Gemini API quota exceeded"))
    planner = InterviewPlanner(llm=mock_llm, max_retries=2)

    with pytest.raises(PlannerError) as exc_info:
        planner.plan_interview(sample_create_request)

    assert "Failed to generate valid interview plan after 2 attempts" in str(exc_info.value)


def test_planner_missing_api_key_error(monkeypatch, sample_create_request: InterviewCreateRequest):
    from app.core import config

    monkeypatch.setattr(config.settings, "GEMINI_API_KEY", "")
    planner = InterviewPlanner(llm=None)

    with pytest.raises(PlannerError) as exc_info:
        planner.plan_interview(sample_create_request)

    assert "GEMINI_API_KEY is not configured" in str(exc_info.value)
