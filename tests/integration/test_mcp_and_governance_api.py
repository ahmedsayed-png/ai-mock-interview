import json
from fastapi.testclient import TestClient
from app.core.config import settings


def test_mcp_jsonrpc_and_governance_endpoints(client: TestClient, monkeypatch):
    monkeypatch.setattr(
        settings,
        "API_KEYS_JSON",
        json.dumps({"hr-test-key": {"actor": "hr@test.local", "role": "hr_admin"}}),
    )
    monkeypatch.setattr(settings, "ERPNEXT_ENABLED", False)
    monkeypatch.setattr(settings, "ERPNEXT_API_KEY", "")
    hr_headers = {"X-API-Key": "hr-test-key"}

    # Unauthenticated requests must NOT receive HR_ADMIN privileges (403 in dev)
    assert client.get("/api/v1/approvals").status_code == 403
    assert client.get("/api/v1/metrics/llm").status_code == 403
    assert client.get("/api/v1/audit-logs").status_code == 403
    assert client.get("/api/v1/erpnext/job-openings").status_code == 403

    # Genuine empty authorized responses before any audit events
    assert client.get("/api/v1/approvals", headers=hr_headers).json()["items"] == []
    assert client.get("/api/v1/audit-logs", headers=hr_headers).json()["items"] == []
    assert client.get("/api/v1/metrics/llm", headers=hr_headers).json()["summary"]["total_calls"] == 0
    assert client.get("/api/v1/erpnext/job-openings", headers=hr_headers).json()["items"] == []

    # 1. MCP initialize (authenticated HR_ADMIN)
    init_resp = client.post("/mcp", headers=hr_headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp.status_code == 200
    assert init_resp.json()["result"]["serverInfo"]["name"] == "ai-mock-interview-mcp"

    # 2. MCP tools/list
    tools_resp = client.post("/mcp", headers=hr_headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert tools_resp.status_code == 200
    tool_names = [t["name"] for t in tools_resp.json()["result"]["tools"]]
    assert "erpnext_search_job_openings" in tool_names
    assert "interview_get_session_summary" in tool_names

    # 3. MCP tools/call (session lookup for non-existent session)
    call_resp = client.post(
        "/mcp",
        headers=hr_headers,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "interview_get_session_summary", "arguments": {"session_id": "nonexistent-id"}},
        },
    )
    assert call_resp.status_code == 200
    assert call_resp.json()["result"]["isError"] is False

    # 4. Governance & Observability endpoints (populated authorized response after MCP call)
    audit_resp = client.get("/api/v1/audit-logs", headers=hr_headers)
    assert audit_resp.status_code == 200
    assert len(audit_resp.json()["items"]) == 1
    assert audit_resp.json()["items"][0]["event_type"] == "mcp_tool_call"

    # 5. When AUTH_REQUIRED=true, missing/invalid key returns 401
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    assert client.get("/api/v1/approvals").status_code == 401
    assert client.get("/api/v1/erpnext/job-openings", headers={"X-API-Key": "wrong-key"}).status_code == 401
