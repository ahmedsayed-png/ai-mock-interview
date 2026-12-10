import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.agents.evaluators.communication_evaluator import CommunicationEvaluator
from app.agents.evaluators.follow_up_generator import FollowUpGenerator
from app.agents.evaluators.technical_evaluator import TechnicalEvaluator
from app.agents.intent_classifier import IntentClassifier
from app.agents.planner import InterviewPlanner, PlannerError
from app.agents.report_generator import ReportGenerator
from app.api.schemas.common import CandidateIntent, ExperienceLevel, InterviewType
from app.api.schemas.evaluation import (
    CommunicationEvaluation,
    IntentClassificationResult,
    TechnicalEvaluation,
)
from app.api.schemas.interview import InterviewCreateRequest
from app.core.resilience import (
    CircuitBreaker,
    RetryPolicy,
    invoke_structured_llm,
    resilient_llm_invoke,
)
from app.graph.nodes.evaluation import (
    evaluate_communication_node,
    evaluate_technical_node,
    merge_evaluations_node,
)


def test_structured_output_with_and_without_usage_metadata():
    parsed_obj = IntentClassificationResult(
        intent=CandidateIntent.ANSWER, confidence=0.95, reasoning="Answer"
    )

    # 1. With usage_metadata (include_raw=True dict)
    raw_msg = SimpleNamespace(usage_metadata={"input_tokens": 120, "output_tokens": 35})
    llm_with_usage = MagicMock()
    llm_with_usage.with_structured_output.return_value.invoke.return_value = {
        "raw": raw_msg,
        "parsed": parsed_obj,
        "parsing_error": None,
    }
    out, meta = invoke_structured_llm(
        llm_with_usage,
        IntentClassificationResult,
        [],
        agent_name="test_with_usage",
        circuit_breaker=CircuitBreaker("t1", failure_threshold=5),
    )
    assert out.intent == CandidateIntent.ANSWER
    assert meta["prompt_tokens"] == 120
    assert meta["completion_tokens"] == 35
    assert meta["tokens_available"] is True

    # 2. Without usage_metadata -> None (never fabricated 0)
    raw_no_usage = SimpleNamespace()
    llm_no_usage = MagicMock()
    llm_no_usage.with_structured_output.return_value.invoke.return_value = {
        "raw": raw_no_usage,
        "parsed": parsed_obj,
        "parsing_error": None,
    }
    out2, meta2 = invoke_structured_llm(
        llm_no_usage,
        IntentClassificationResult,
        [],
        agent_name="test_no_usage",
        circuit_breaker=CircuitBreaker("t2", failure_threshold=5),
    )
    assert out2.intent == CandidateIntent.ANSWER
    assert meta2["prompt_tokens"] is None
    assert meta2["completion_tokens"] is None
    assert meta2["tokens_available"] is False


def test_transient_failure_then_retry_success_in_structured_llm():
    parsed_obj = TechnicalEvaluation(
        score=8.0, strengths=["Solid"], weaknesses=[], missing_concepts=[], technical_feedback="Good"
    )
    calls = {"n": 0}

    def flaky_invoke(msgs):
        calls["n"] += 1
        if calls["n"] < 2:
            raise ConnectionError("Temporary network glitch")
        return {
            "raw": SimpleNamespace(usage_metadata={"input_tokens": 80, "output_tokens": 20}),
            "parsed": parsed_obj,
            "parsing_error": None,
        }

    llm = MagicMock()
    llm.with_structured_output.return_value.invoke.side_effect = flaky_invoke

    out, meta = invoke_structured_llm(
        llm,
        TechnicalEvaluation,
        [],
        agent_name="test_retry",
        retry_policy=RetryPolicy(max_attempts=3, base_delay=0.01),
        circuit_breaker=CircuitBreaker("t_retry", failure_threshold=5),
    )
    assert out.score == 8.0
    assert calls["n"] == 2
    assert meta["attempts"] == 2
    assert meta["prompt_tokens"] == 80


def test_quota_exhaustion_fails_fast_with_single_attempt_across_agents():
    # IntentClassifier
    ic_calls = {"n": 0}
    ic_llm = MagicMock()
    def raise_quota_ic(*a, **kw):
        ic_calls["n"] += 1
        raise RuntimeError("429 ResourceExhausted: Quota exceeded")
    ic_llm.with_structured_output.return_value.invoke.side_effect = raise_quota_ic
    ic = IntentClassifier(llm=ic_llm)
    ic_res = ic.classify_intent("My answer is...", "Explain GIL")
    assert ic_res.intent == CandidateIntent.ANSWER
    assert ic_calls["n"] == 1
    assert ic.last_trace["error_category"] == "quota_exhausted"
    assert ic.last_trace["tokens_available"] is False

    # FollowUpGenerator
    fu_calls = {"n": 0}
    fu_llm = MagicMock()
    def raise_quota_fu(*a, **kw):
        fu_calls["n"] += 1
        raise RuntimeError("429 ResourceExhausted: Quota exceeded")
    fu_llm.invoke.side_effect = raise_quota_fu
    fu = FollowUpGenerator(llm=fu_llm)
    hint = fu.generate_hint({"question_text": "Explain GIL", "skill": "Python"}, "hint please")
    assert "Python" in hint
    assert fu_calls["n"] == 1
    assert fu.last_trace["error_category"] == "quota_exhausted"

    # InterviewPlanner must NOT loop max_retries times on quota exhaustion
    pl_calls = {"n": 0}
    pl_llm = MagicMock()
    def raise_quota_pl(*a, **kw):
        pl_calls["n"] += 1
        raise RuntimeError("429 ResourceExhausted: Quota exceeded")
    pl_llm.with_structured_output.return_value.invoke.side_effect = raise_quota_pl
    planner = InterviewPlanner(llm=pl_llm, max_retries=3)
    req = InterviewCreateRequest(
        candidate_name="Test",
        job_role="Backend Engineer",
        experience_level=ExperienceLevel.MID,
        interview_type=InterviewType.TECHNICAL,
        language="English",
        number_of_questions=2,
    )
    try:
        planner.plan_interview(req)
        assert False, "Expected PlannerError"
    except PlannerError as err:
        assert "quota" in str(err).lower()
    assert pl_calls["n"] == 1


def test_timeout_handling_triggers_timeout_error_and_safe_fallback():
    def slow_fn():
        time.sleep(0.2)
        return "too late"

    try:
        resilient_llm_invoke(
            slow_fn,
            agent_name="test_timeout",
            timeout_seconds=0.02,
            retry_policy=RetryPolicy(max_attempts=1),
            circuit_breaker=CircuitBreaker("t_timeout", failure_threshold=5),
        )
        assert False, "Expected TimeoutError"
    except TimeoutError:
        pass


def test_trace_creation_on_success_and_failure_in_evaluation_nodes():
    # Success Technical + Failure Communication -> merge_evaluations_node records both traces
    tech_llm = MagicMock()
    tech_llm.with_structured_output.return_value.invoke.return_value = {
        "raw": SimpleNamespace(usage_metadata={"input_tokens": 50, "output_tokens": 15}),
        "parsed": TechnicalEvaluation(
            score=8.5, strengths=["Good"], weaknesses=[], missing_concepts=[], technical_feedback="Nice"
        ),
        "parsing_error": None,
    }
    tech_eval = TechnicalEvaluator(llm=tech_llm)
    t_res = tech_eval.evaluate("answer", {"question_text": "Q", "skill": "Python"}, "Engineer", "mid")
    t_dict = t_res.model_dump()
    t_dict["_trace"] = tech_eval.last_trace

    comm_llm = MagicMock()
    comm_llm.with_structured_output.return_value.invoke.side_effect = RuntimeError("429 ResourceExhausted")
    comm_eval = CommunicationEvaluator(llm=comm_llm)
    c_res = comm_eval.evaluate("answer", {"question_text": "Q"}, "Engineer", "mid")
    c_dict = c_res.model_dump()
    c_dict["_trace"] = comm_eval.last_trace

    merged = merge_evaluations_node(
        {
            "technical_evaluation": t_dict,
            "communication_evaluation": c_dict,
            "execution_trace": [],
        }
    )
    traces = merged["execution_trace"]
    assert len(traces) == 2
    assert traces[0]["component"] == "evaluate_technical"
    assert traces[0]["status"] == "success"
    assert traces[0]["prompt_tokens"] == 50
    assert traces[0]["tokens_available"] is True

    assert traces[1]["component"] == "evaluate_communication"
    assert traces[1]["error_category"] == "quota_exhausted"
    assert traces[1]["prompt_tokens"] is None
    assert traces[1]["tokens_available"] is False


def test_report_generator_records_trace_and_preserves_scores():
    rep_llm = MagicMock()
    rep_llm.with_structured_output.return_value.invoke.side_effect = RuntimeError("429 ResourceExhausted")
    rg = ReportGenerator(llm=rep_llm)
    out = rg.generate_report(
        candidate_name="Dana",
        job_role="Backend Engineer",
        experience_level="mid",
        interview_type="technical",
        total_questions=1,
        question_results=[{"skill": "Python", "technical_score": 8.0, "communication_score": 7.0, "average_score": 7.5, "status": "answered"}],
        skipped_questions=[],
    )
    assert out.overall_score == 7.5
    assert rg.last_trace["error_category"] == "quota_exhausted"
    assert rg.last_trace["tokens_available"] is False
