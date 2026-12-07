import json
import uuid
from typing import Any, Dict, List, Optional
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import CircuitBreaker, RetryPolicy
from app.mcp.server import MCPServer

logger = get_logger(__name__)


class MCPError(RuntimeError):
    """Raised when an MCP client call fails."""


class MCPClient:
    """Client for invoking MCP tools either over HTTP JSON-RPC 2.0 or in-process."""

    def __init__(
        self,
        server_url: Optional[str] = None,
        local_server: Optional[MCPServer] = None,
        circuit_breaker: Optional[CircuitBreaker] = None,
        retry_policy: Optional[RetryPolicy] = None,
    ):
        self.server_url = (server_url if server_url is not None else settings.MCP_SERVER_URL or "").strip()
        self.local_server = local_server
        self.circuit_breaker = circuit_breaker or CircuitBreaker("mcp")
        self.retry_policy = retry_policy or RetryPolicy(retryable_exceptions=(httpx.RequestError, MCPError))

    def _send(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        payload = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": method,
            "params": params or {},
        }
        if self.server_url:
            def _remote() -> Dict[str, Any]:
                with httpx.Client(timeout=10.0) as client:
                    resp = client.post(self.server_url, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                    if "error" in data:
                        raise MCPError(data["error"].get("message", "Unknown MCP error"))
                    return data.get("result", {})

            return self.circuit_breaker.call(self.retry_policy.execute, _remote)

        server = self.local_server or MCPServer()
        resp = server.handle_jsonrpc(payload)
        if "error" in resp:
            raise MCPError(resp["error"].get("message", "Unknown MCP error"))
        return resp.get("result", {})

    def initialize(self) -> Dict[str, Any]:
        return self._send("initialize")

    def list_tools(self) -> List[Dict[str, Any]]:
        res = self._send("tools/list")
        return res.get("tools", [])

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Any:
        res = self._send("tools/call", {"name": name, "arguments": arguments or {}})
        content = res.get("content", [])
        if content and isinstance(content, list) and content[0].get("type") == "text":
            text = content[0].get("text", "")
            try:
                return json.loads(text)
            except Exception:
                return text
        return res
