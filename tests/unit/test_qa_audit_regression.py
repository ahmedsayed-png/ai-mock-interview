import json
import threading
import time
import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.observability import (
    AGENT_ITERATION_THRESHOLD,
    DAILY_AI_COST_THRESHOLD_USD,
    TOKEN_THRESHOLD_PER_CALL,
    evaluate_governance_thresholds,
    record_llm_usage,
)
from app.core.resilience import CircuitBreaker, CircuitBreakerOpenError, CircuitState, RetryPolicy
from app.database.connection import get_db
from app.integrations.erpnext.client import ERPNextClient
from app.main import create_application
from app.mcp.client import MCPClient, MCPError
from app.mcp.server import MCPServer


def test_retry_policy_exponential_backoff_and_no_4xx_retry(monkeypatch):
    sleeps = []
    monkeypatch.setattr(time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr("app.core.resilience.random.uniform", lambda _a, _b: 0.0)

    attempts = {"n": 0}

    def always_timeout():
        attempts["n"] += 1
        raise httpx.ConnectTimeout("timeout")

    rp = RetryPolicy(
        max_attempts=4,  # 1 initial + 3 retries -> 2s, 4s, 8s
        base_delay=2.0,
        retryable_exceptions=(httpx.RequestError,),
    )
    with pytest.raises(httpx.ConnectTimeout):
        rp.execute(always_timeout)

    assert attempts["n"] == 4
    assert sleeps == [2.0, 4.0, 8.0]

    # Permanent 4xx in ERPNextClient must NOT be retried
    call_count = {"n": 0}

    def handler_403(_req: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        return httpx.Response(403, json={"message": "Forbidden"})

    client = ERPNextClient(
        base_url="http://mock-erpnext",
        api_key="k",
        api_secret="s",
        http_client=httpx.Client(transport=httpx.MockTransport(handler_403)),
    )
    with pytest.raises(httpx.HTTPStatusError):
        client.list_job_openings()
    assert call_count["n"] == 1


def test_circuit_breaker_half_open_single_trial_and_recovery(monkeypatch):
    now = {"t": 100.0}
    monkeypatch.setattr(time, "monotonic", lambda: now["t"])

    cb = CircuitBreaker("test-cb", failure_threshold=5, recovery_timeout=30.0)
    for _ in range(5):
        with pytest.raises(RuntimeError):
            cb.call(lambda: (_ for _ in ()).throw(RuntimeError("fail")))
    assert cb.state == CircuitState.OPEN

    # Before 30s, fast-fail
    now["t"] = 120.0
    with pytest.raises(CircuitBreakerOpenError):
        cb.call(lambda: "blocked")

    # After 30s, transitions to HALF_OPEN and allows only ONE trial concurrently
    now["t"] = 131.0
    assert cb.state == CircuitState.HALF_OPEN

    entered = threading.Event()
    release = threading.Event()

    def slow_trial():
        entered.set()
        release.wait(timeout=2.0)
        return "recovered"

    result_box = {}
    t1 = threading.Thread(target=lambda: result_box.setdefault("res", cb.call(slow_trial)))
    t1.start()
    entered.wait(timeout=2.0)

    # Second concurrent request while trial is in flight must be rejected
    with pytest.raises(CircuitBreakerOpenError):
        cb.call(lambda: "second-concurrent")

    release.set()
    t1.join(timeout=2.0)
    assert result_box["res"] == "recovered"
    assert cb.state == CircuitState.CLOSED


def test_governance_thresholds_evaluated_and_surfaced(db_session):
    record_llm_usage(
        db=db_session,
        agent_name="HeavyAgent",
        model_name="gemini-1.5-pro",
        prompt_tokens=2000,
        completion_tokens=500,
        iterations=8,
        latency_ms=250.0,
        session_id="sess-gov",
    )
    from app.database.models.governance import LLMUsageMetric

    rows = db_session.query(LLMUsageMetric).filter(LLMUsageMetric.session_id == "sess-gov").all()
    gov = evaluate_governance_thresholds(rows)
    assert gov["thresholds"]["daily_cost_usd"] == DAILY_AI_COST_THRESHOLD_USD
    assert gov["thresholds"]["tokens_per_call"] == TOKEN_THRESHOLD_PER_CALL
    assert gov["thresholds"]["iterations_per_execution"] == AGENT_ITERATION_THRESHOLD
    alert_types = {a["type"] for a in gov["alerts"]}
    assert "token_threshold_exceeded" in alert_types
    assert "iteration_threshold_exceeded" in alert_types


def test_mcp_protocol_and_auth_enforcement(db_session, monkeypatch):
    # In-process MCP client/server lifecycle
    server = MCPServer(db=db_session)
    client = MCPClient(local_server=server)
    init_res = client.initialize()
    assert init_res["protocolVersion"] == MCPServer.PROTOCOL_VERSION

    tools = client.list_tools()
    assert len(tools) >= 6

    with pytest.raises(MCPError, match="Unknown tool"):
        client.call_tool("nonexistent_tool", {})

    # HTTP /mcp endpoint authorization when AUTH_REQUIRED=true
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(
        settings,
        "API_KEYS_JSON",
        json.dumps({
            "cand-key": {"actor": "cand@test.local", "role": "candidate"},
            "svc-key": {"actor": "svc@test.local", "role": "system_service"},
        }),
    )
    app = create_application()
    app.dependency_overrides[get_db] = lambda: db_session
    http_client = TestClient(app)

    # Unauthenticated -> 401
    assert http_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 401
    # Candidate -> 403
    assert (
        http_client.post(
            "/mcp",
            headers={"X-API-Key": "cand-key"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        ).status_code
        == 403
    )
    # System Service -> 200
    ok_resp = http_client.post(
        "/mcp",
        headers={"X-API-Key": "svc-key"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert ok_resp.status_code == 200


def test_openapi_schema_and_lightweight_load_latency(db_session):
    app = create_application()
    app.dependency_overrides[get_db] = lambda: db_session
    http_client = TestClient(app)

    schema_resp = http_client.get("/openapi.json")
    assert schema_resp.status_code == 200
    paths = schema_resp.json()["paths"]
    for expected_path in (
        "/api/v1/resumes/upload",
        "/api/v1/skill-gaps/generate",
        "/api/v1/roadmap/generate",
        "/api/v1/performance/compare",
        "/mcp",
    ):
        assert expected_path in paths

    # Lightweight isolated load test (30 requests)
    start = time.perf_counter()
    for _ in range(30):
        r = http_client.get("/api/v1/performance/trends")
        assert r.status_code == 200
    elapsed = time.perf_counter() - start
    assert elapsed < 10.0


def test_production_requires_auth_and_dev_never_grants_hr_admin(db_session, monkeypatch):
    # In dev/test with AUTH_REQUIRED=false, unauthenticated callers must NOT get HR_ADMIN
    monkeypatch.setattr(settings, "AUTH_REQUIRED", False)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    app = create_application()
    app.dependency_overrides[get_db] = lambda: db_session
    http_client = TestClient(app)

    assert http_client.get("/api/v1/audit-logs").status_code == 403

    # In production, authentication is ALWAYS required even if AUTH_REQUIRED=false
    monkeypatch.setattr(settings, "APP_ENV", "production")
    assert http_client.get("/api/v1/audit-logs").status_code == 401
    assert "*" not in settings.cors_origins_list
