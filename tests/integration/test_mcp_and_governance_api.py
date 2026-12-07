from fastapi.testclient import TestClient


def test_mcp_jsonrpc_and_governance_endpoints(client: TestClient):
    # 1. MCP initialize
    init_resp = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp.status_code == 200
    assert init_resp.json()["result"]["serverInfo"]["name"] == "ai-mock-interview-mcp"

    # 2. MCP tools/list
    tools_resp = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert tools_resp.status_code == 200
    tool_names = [t["name"] for t in tools_resp.json()["result"]["tools"]]
    assert "erpnext_search_job_openings" in tool_names
    assert "interview_get_session_summary" in tool_names

    # 3. MCP tools/call (session lookup for non-existent session)
    call_resp = client.post("/mcp", json={
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "interview_get_session_summary", "arguments": {"session_id": "nonexistent-id"}},
    })
    assert call_resp.status_code == 200
    assert call_resp.json()["result"]["isError"] is False

    # 4. Governance & Observability endpoints
    assert client.get("/api/v1/approvals").status_code == 200
    assert client.get("/api/v1/audit-logs").status_code == 200
    assert client.get("/api/v1/metrics/llm").status_code == 200
    assert client.get("/api/v1/erpnext/job-openings").status_code == 200
