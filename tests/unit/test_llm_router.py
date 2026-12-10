"""Unit & integration tests for Multi-API-Key Router, Quota Groups, Token Budgets & Failover."""

import concurrent.futures
import json
from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.models.interview_session import InterviewSession
from app.services.agent_activity_service import AgentActivityService, activity_trace_scope
from app.services.llm_router import (
    LLMKeyRouter,
    NoEligibleAPIKeyError,
    classify_router_error,
    mask_api_key,
    sanitize_secret_text,
)


def _fresh_router() -> LLMKeyRouter:
    r = LLMKeyRouter()
    r._secrets.clear()
    r._keys.clear()
    r._quota_groups.clear()
    r._routing_events.clear()
    return r


def test_secret_masking_and_sanitization():
    secret = "AIzaSySecretTestKey1234567890"
    assert mask_api_key(secret) == "AIza...7890"
    sanitized = sanitize_secret_text(f"Error with key {secret} and sk-proj-abcdef12345678", [secret])
    assert secret not in sanitized
    assert "sk-proj-" not in sanitized
    assert "[REDACTED_KEY]" in sanitized


def test_least_utilized_selection_and_concurrent_safety():
    router = _fresh_router()
    router.register_key_for_test(key_id="k1", api_key="AIzaKey11111111", quota_group="pool-1", token_budget=1000)
    router.register_key_for_test(key_id="k2", api_key="AIzaKey22222222", quota_group="pool-2", token_budget=1000)

    # k1 has higher usage -> k2 must be selected
    router.record_usage(key_id="k1", agent_name="Planner", prompt_tokens=300, completion_tokens=100, latency_ms=50.0)
    chosen = router.select_key(agent_name="Planner")
    assert chosen.key_id == "k2"

    # Concurrent selections never crash and return valid keys
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(router.select_key, agent_name="Evaluator") for _ in range(16)]
        results = [f.result() for f in futs]
        assert all(r.key_id in ("k1", "k2") for r in results)


def test_token_budget_thresholds_warning_critical_and_stop():
    router = _fresh_router()
    router.register_key_for_test(key_id="k1", api_key="AIzaKeyBudget11", quota_group="pool-1", token_budget=1000)

    # 800 tokens -> 80% warning
    router.record_usage(key_id="k1", agent_name="Planner", prompt_tokens=600, completion_tokens=200, latency_ms=20.0)
    snap = router.get_dashboard_snapshot()
    assert snap["keys"][0]["utilization_pct"] == 80.0
    assert snap["keys"][0]["estimated_tokens_remaining"] == 200
    assert any(e["event_type"] == "API_BUDGET_WARNING" for e in snap["routing_activity"])

    # +150 tokens -> 95% stop threshold -> key excluded from selection
    router.record_usage(key_id="k1", agent_name="Planner", prompt_tokens=100, completion_tokens=50, latency_ms=20.0)
    with pytest.raises(NoEligibleAPIKeyError):
        router.select_key(agent_name="Planner")


def test_shared_quota_group_429_failover_to_independent_provider():
    router = _fresh_router()
    router.cooldown_seconds = 60.0
    router.max_retries = 3
    router.provider_priority = ["gemini", "openai"]
    # Two Gemini keys sharing 'gemini-shared-pool' + one independent OpenAI key
    router.register_key_for_test(key_id="gem-a", api_key="AIzaGemA11111", provider="gemini", model="gemini-3.1-flash-lite", quota_group="gemini-shared-pool")
    router.register_key_for_test(key_id="gem-b", api_key="AIzaGemB22222", provider="gemini", model="gemini-3.1-flash-lite", quota_group="gemini-shared-pool")
    router.register_key_for_test(key_id="oai-1", api_key="sk-OpenAI1111111", provider="openai", model="gpt-4o-mini", quota_group="openai-pool")

    called_keys = []

    def fake_build(ks, temperature=0.2, model_override=None):
        return MagicMock(name=ks.key_id)

    def fake_call(model, ks):
        called_keys.append(ks.key_id)
        if ks.provider == "gemini":
            raise RuntimeError("429 ResourceExhausted: quota exceeded")
        return "ok-from-openai", {"prompt_tokens": 50, "completion_tokens": 25}

    with patch.object(router, "build_model_for_key", side_effect=fake_build), patch("time.sleep"):
        res, meta = router.execute_with_failover(
            agent_name="InterviewPlanner",
            call_fn=fake_call,
            requires_structured_output=True,
        )

    assert res == "ok-from-openai"
    assert meta["provider"] == "openai"
    # Critical: gem-b in the SAME shared quota group was NOT tried after gem-a hit 429!
    assert called_keys == ["gem-a", "oai-1"]
    snap = router.get_dashboard_snapshot()
    assert snap["usage_analytics"]["failover_count"] == 1
    assert any(e["event_type"] == "API_PROVIDER_SWITCHED" for e in snap["routing_activity"])


def test_auth_error_disables_key_and_error_classification():
    assert classify_router_error(RuntimeError("401 API key not valid")) == "auth_error"
    assert classify_router_error(RuntimeError("429 ResourceExhausted")) == "rate_limit"
    assert classify_router_error(RuntimeError("400 Bad Request invalid argument")) == "invalid_request"
    assert classify_router_error(TimeoutError("503 Service Unavailable")) == "transient"

    router = _fresh_router()
    router.register_key_for_test(key_id="bad-key", api_key="AIzaBadKey1111", quota_group="pool-bad")
    router.record_failure(key_id="bad-key", agent_name="Planner", exc=RuntimeError("403 PermissionDenied"))
    assert router.get_dashboard_snapshot()["keys"][0]["enabled"] is False
    assert router.get_dashboard_snapshot()["keys"][0]["health_status"] == "disabled"


def test_admin_api_management_rbac_and_agent_activity_integration(
    client: TestClient,
    db_session: Session,
):
    api_keys = json.dumps({
        "key-cand": {"actor": "cand-1", "role": "candidate"},
        "key-hr": {"actor": "hr-1", "role": "hr_admin"},
    })
    sess = InterviewSession(
        candidate_name="Router Tester",
        job_role="Data Engineer",
        experience_level="mid",
        interview_type="technical",
        language="English",
        number_of_questions=1,
        interview_status="in_progress",
    )
    db_session.add(sess)
    db_session.commit()

    router = _fresh_router()
    router.register_key_for_test(key_id="gem-1", api_key="AIzaRealSecret9999", quota_group="pool-1", token_budget=5000)

    with (
        patch.object(settings, "AUTH_REQUIRED", True),
        patch.object(settings, "API_KEYS_JSON", api_keys),
        patch("app.api.routes.api_management.get_llm_router", return_value=router),
        patch("app.services.agent_activity_service.SessionLocal", return_value=db_session),
    ):
        with patch.object(db_session, "close", return_value=None):
            with activity_trace_scope(session_id=sess.id):
                with patch.object(router, "build_model_for_key", return_value=MagicMock()):
                    router.execute_with_failover(
                        agent_name="TechnicalEvaluator",
                        call_fn=lambda m, ks: ("ok", {"prompt_tokens": 120, "completion_tokens": 80}),
                    )

        # Candidate cannot access admin API Management endpoints (403)
        assert client.get("/api/v1/admin/api-management/overview", headers={"X-API-Key": "key-cand"}).status_code == 403
        assert client.patch("/api/v1/admin/api-management/keys/gem-1", headers={"X-API-Key": "key-cand"}, json={"enabled": False}).status_code == 403

        # HR Admin gets safe overview without raw secret
        ov = client.get("/api/v1/admin/api-management/overview", headers={"X-API-Key": "key-hr"})
        assert ov.status_code == 200
        body_text = json.dumps(ov.json())
        assert "AIzaRealSecret9999" not in body_text
        assert ov.json()["usage_analytics"]["total_tokens"] == 200

        # HR Admin can toggle key and update config
        toggled = client.patch("/api/v1/admin/api-management/keys/gem-1", headers={"X-API-Key": "key-hr"}, json={"enabled": False})
        assert toggled.status_code == 200
        assert toggled.json()["enabled"] is False

        cfg = client.patch(
            "/api/v1/admin/api-management/config",
            headers={"X-API-Key": "key-hr"},
            json={"warning_pct": 75.0, "max_retries": 4},
        )
        assert cfg.status_code == 200
        assert cfg.json()["warning_pct"] == 75.0
        assert cfg.json()["max_retries"] == 4

        # Verify routing events were persisted into Agent Activity
        evs = AgentActivityService(db_session).list_session_events(sess.id)[0]
        ev_types = {e.event_type for e in evs}
        assert "API_KEY_SELECTED" in ev_types
        assert "API_REQUEST_STARTED" in ev_types
        assert "API_USAGE_RECORDED" in ev_types
