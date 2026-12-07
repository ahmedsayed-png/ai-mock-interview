import json
from typing import Any, Callable, Dict, List, Optional
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.security import record_audit_event, validate_safe_identifier
from app.database.repositories.interview_repository import InterviewRepository
from app.integrations.erpnext.client import ERPNextClient

logger = get_logger(__name__)


class MCPServer:
    """JSON-RPC 2.0 Model Context Protocol (MCP) Server exposing Recruitment & Interview tools."""

    PROTOCOL_VERSION = "2024-11-05"

    def __init__(
        self,
        db: Optional[Session] = None,
        erpnext_client: Optional[ERPNextClient] = None,
    ):
        self.db = db
        self.erpnext = erpnext_client or ERPNextClient()
        self._tools: Dict[str, Dict[str, Any]] = {}
        self._handlers: Dict[str, Callable[[Dict[str, Any]], Any]] = {}
        self._register_default_tools()

    def register_tool(
        self,
        name: str,
        description: str,
        input_schema: Dict[str, Any],
        handler: Callable[[Dict[str, Any]], Any],
    ) -> None:
        self._tools[name] = {
            "name": name,
            "description": description,
            "inputSchema": input_schema,
        }
        self._handlers[name] = handler

    def _register_default_tools(self) -> None:
        self.register_tool(
            name="erpnext_search_job_openings",
            description="Search open Job Openings in ERPNext.",
            input_schema={
                "type": "object",
                "properties": {"status": {"type": "string", "default": "Open"}},
            },
            handler=lambda args: self.erpnext.list_job_openings(status=args.get("status", "Open")),
        )
        self.register_tool(
            name="erpnext_get_job_opening",
            description="Get full Job Opening details by ID.",
            input_schema={
                "type": "object",
                "properties": {"job_opening_id": {"type": "string"}},
                "required": ["job_opening_id"],
            },
            handler=lambda args: self.erpnext.get_job_opening(args["job_opening_id"]),
        )
        self.register_tool(
            name="erpnext_get_designation_skills",
            description="Get required skills for an ERPNext Designation.",
            input_schema={
                "type": "object",
                "properties": {"designation": {"type": "string"}},
                "required": ["designation"],
            },
            handler=lambda args: {"designation": args["designation"], "skills": self.erpnext.get_designation_skills(args["designation"])},
        )
        self.register_tool(
            name="erpnext_search_job_applicants",
            description="Find a Job Applicant in ERPNext by email or name.",
            input_schema={
                "type": "object",
                "properties": {
                    "email_id": {"type": "string"},
                    "applicant_name": {"type": "string"},
                },
            },
            handler=lambda args: self.erpnext.find_job_applicant(
                email_id=args.get("email_id"),
                applicant_name=args.get("applicant_name"),
            ),
        )
        self.register_tool(
            name="erpnext_create_or_update_assessment",
            description="Idempotently create or update an AI Mock Interview Assessment in ERPNext.",
            input_schema={
                "type": "object",
                "properties": {
                    "session_id": {"type": "string"},
                    "payload": {"type": "object"},
                },
                "required": ["session_id", "payload"],
            },
            handler=lambda args: self.erpnext.create_or_update_assessment(args["session_id"], args["payload"]),
        )
        self.register_tool(
            name="interview_get_session_summary",
            description="Retrieve an AI Mock Interview session summary and status from PostgreSQL.",
            input_schema={
                "type": "object",
                "properties": {"session_id": {"type": "string"}},
                "required": ["session_id"],
            },
            handler=self._handle_get_session_summary,
        )

    def _handle_get_session_summary(self, args: Dict[str, Any]) -> Dict[str, Any]:
        if self.db is None:
            raise RuntimeError("Database session not available in MCPServer context.")
        sid = validate_safe_identifier(args["session_id"], "session_id")
        repo = InterviewRepository(self.db)
        session = repo.get_session_by_id(sid)
        if not session:
            return {"found": False, "session_id": sid}
        return {
            "found": True,
            "session_id": session.id,
            "candidate_name": session.candidate_name,
            "job_role": session.job_role,
            "interview_status": session.interview_status,
            "current_question_index": session.current_question_index,
            "number_of_questions": session.number_of_questions,
            "erpnext_job_opening": session.erpnext_job_opening,
            "erpnext_job_applicant": session.erpnext_job_applicant,
            "erpnext_assessment_id": session.erpnext_assessment_id,
            "erpnext_interview_id": session.erpnext_interview_id,
        }

    def list_tools(self) -> List[Dict[str, Any]]:
        return list(self._tools.values())

    def handle_jsonrpc(self, request_body: Dict[str, Any], actor: str = "mcp-client") -> Dict[str, Any]:
        req_id = request_body.get("id")
        method = request_body.get("method", "")
        params = request_body.get("params") or {}

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": self.PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}, "resources": {"subscribe": False}},
                    "serverInfo": {"name": "ai-mock-interview-mcp", "version": "1.0.0"},
                }
            elif method == "tools/list":
                result = {"tools": self.list_tools()}
            elif method == "tools/call":
                tool_name = params.get("name", "")
                arguments = params.get("arguments") or {}
                if tool_name not in self._handlers:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
                    }
                if not isinstance(arguments, dict):
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32602, "message": "Tool arguments must be an object."},
                    }
                output = self._handlers[tool_name](arguments)
                record_audit_event(
                    self.db,
                    event_type="mcp_tool_call",
                    action=tool_name,
                    actor=actor,
                    resource_type="MCPTool",
                    resource_id=tool_name,
                    status_str="success",
                )
                result = {
                    "content": [{"type": "text", "text": json.dumps(output, default=str)}],
                    "isError": False,
                }
            elif method == "resources/list":
                result = {
                    "resources": [
                        {"uri": "erpnext://job-openings", "name": "Open Job Openings", "mimeType": "application/json"},
                    ]
                }
            elif method == "resources/read":
                uri = params.get("uri", "")
                if uri == "erpnext://job-openings":
                    data = self.erpnext.list_job_openings() if self.erpnext.is_configured else []
                    result = {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(data)}]}
                else:
                    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32002, "message": f"Resource not found: {uri}"}}
            else:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}

            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            logger.error(f"MCPServer error handling '{method}': {exc}", exc_info=True)
            record_audit_event(
                self.db,
                event_type="mcp_tool_call",
                action=method,
                actor=actor,
                status_str="error",
                details={"error": str(exc)},
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }
