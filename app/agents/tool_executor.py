"""Validated runtime tool registry and safe executor for the LangGraph interview agent."""

import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from pydantic import BaseModel, Field, ValidationError

from app.core.logging import get_logger
from app.core.security import validate_safe_identifier
from app.tools.interview_tools import (
    calculate_interview_statistics,
    format_interview_history,
)

logger = get_logger(__name__)

MAX_TOOL_CALLS_PER_TURN = 2


class ToolCallRequest(BaseModel):
    """Structured tool invocation request emitted by an agent."""
    tool_name: str = Field(min_length=1, description="Registered tool name to invoke")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="Validated arguments for the tool")
    reason: str = Field(default="", description="Why the agent needs this tool")


class ToolExecutionResult(BaseModel):
    """Structured, checkpoint-safe result of executing a tool."""
    tool_name: str
    arguments_hash: str
    success: bool
    output: Optional[Any] = None
    error: Optional[str] = None
    cached: bool = False


class RoleSkillsInput(BaseModel):
    """Input for looking up target role competency skills."""
    job_role: str = Field(min_length=1, description="Target job role or designation")
    plan_skills: List[str] = Field(default_factory=list, description="Fallback skills from interview plan")


class QuestionNoveltyInput(BaseModel):
    """Input for checking whether a candidate question duplicates prior questions."""
    candidate_question: str = Field(min_length=1)
    asked_questions: List[str] = Field(default_factory=list)


class CandidateMemoryLookupInput(BaseModel):
    """Input for retrieving candidate cognitive memory summary."""
    candidate_key: str = Field(min_length=1)
    memory_snapshot: Optional[Dict[str, Any]] = None


class JobOpeningRequirementsInput(BaseModel):
    """Input for retrieving MCP-backed job opening requirements."""
    job_opening_id: str = Field(min_length=1, max_length=120)
    fallback_skills: List[str] = Field(default_factory=list)


def _lookup_job_opening_requirements(
    job_opening_id: str,
    fallback_skills: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Lookup job opening skills/requirements via MCPServer/MCPClient with safe fallback."""
    safe_id = validate_safe_identifier(job_opening_id, "job_opening_id")
    skills = list(fallback_skills or [])
    source = "interview_plan"
    designation = None
    try:
        from app.core.config import settings
        if settings.MCP_ENABLED and settings.ERPNEXT_ENABLED:
            from app.mcp.client import MCPClient
            res = MCPClient().call_tool("erpnext_get_job_opening", {"job_opening_id": safe_id})
            if isinstance(res, dict):
                designation = res.get("designation")
                req_skills = res.get("required_skills") or []
                if isinstance(req_skills, list) and req_skills:
                    skills = list(dict.fromkeys([str(s) for s in req_skills] + skills))
                source = "mcp_erpnext"
    except Exception as exc:
        logger.debug(f"MCP job opening lookup unavailable ({type(exc).__name__}).")
    return {
        "job_opening_id": safe_id,
        "designation": designation,
        "skills": skills,
        "source": source,
    }


def _lookup_role_competency_skills(job_role: str, plan_skills: Optional[List[str]] = None) -> Dict[str, Any]:
    """Lookup skills via MCPClient if enabled, falling back cleanly to plan skills."""
    skills = list(plan_skills or [])
    source = "interview_plan"
    try:
        from app.core.config import settings
        if settings.MCP_ENABLED and settings.ERPNEXT_ENABLED:
            from app.mcp.client import MCPClient
            res = MCPClient().call_tool("erpnext_get_designation_skills", {"designation": job_role})
            if isinstance(res, dict) and res.get("skills"):
                skills = list(dict.fromkeys(list(res["skills"]) + skills))
                source = "mcp_erpnext"
    except Exception as exc:
        logger.debug(f"MCP role skill lookup unavailable for '{job_role}': {exc}")
    return {"job_role": job_role, "skills": skills, "source": source}


def _check_question_novelty(candidate_question: str, asked_questions: Optional[List[str]] = None) -> Dict[str, Any]:
    """Deterministically verify a question is not a duplicate of previously asked questions."""
    norm_candidate = " ".join(candidate_question.strip().lower().split())
    norm_asked = {" ".join((q or "").strip().lower().split()) for q in (asked_questions or []) if q}
    is_duplicate = norm_candidate in norm_asked
    return {"is_duplicate": is_duplicate, "checked_count": len(norm_asked)}


def _read_candidate_memory_snapshot(
    candidate_key: str,
    memory_snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Return structured cognitive memory summary available in current session context."""
    snap = memory_snapshot or {}
    return {
        "candidate_key": candidate_key,
        "has_history": bool(snap.get("prior_sessions_count", 0) > 0),
        "demonstrated_competencies": snap.get("demonstrated_competencies", []),
        "repeated_weaknesses": snap.get("repeated_weaknesses", []),
        "previously_asked_topics": snap.get("previously_asked_topics", []),
    }


class AgentToolRegistry:
    """Registry that validates arguments, prevents duplicate calls, and handles tool failures safely."""

    def __init__(self) -> None:
        self._registry: Dict[str, tuple[type[BaseModel], Callable[..., Any]]] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        from app.tools.interview_tools import FormatHistoryInput, StatisticsInput

        self.register(
            "calculate_interview_statistics",
            StatisticsInput,
            lambda args: calculate_interview_statistics.invoke(args),
        )
        self.register(
            "format_interview_history",
            FormatHistoryInput,
            lambda args: format_interview_history.invoke(args),
        )
        self.register(
            "lookup_role_competency_skills",
            RoleSkillsInput,
            lambda args: _lookup_role_competency_skills(**args),
        )
        self.register(
            "check_question_novelty",
            QuestionNoveltyInput,
            lambda args: _check_question_novelty(**args),
        )
        self.register(
            "read_candidate_memory",
            CandidateMemoryLookupInput,
            lambda args: _read_candidate_memory_snapshot(**args),
        )
        self.register(
            "lookup_job_opening_requirements",
            JobOpeningRequirementsInput,
            lambda args: _lookup_job_opening_requirements(**args),
        )

    def register(
        self,
        name: str,
        schema: type[BaseModel],
        handler: Callable[[Dict[str, Any]], Any],
    ) -> None:
        self._registry[name] = (schema, handler)

    def available_tools(self) -> List[str]:
        return sorted(self._registry.keys())

    @staticmethod
    def hash_call(tool_name: str, arguments: Dict[str, Any]) -> str:
        raw = json.dumps({"tool": tool_name, "args": arguments}, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def execute(
        self,
        request: ToolCallRequest,
        prior_results: Optional[List[Dict[str, Any]]] = None,
    ) -> ToolExecutionResult:
        """Validate and execute a tool request with deduplication and safe error handling."""
        args_hash = self.hash_call(request.tool_name, request.arguments)

        # Deduplication check across checkpointed prior_results
        for prev in prior_results or []:
            if prev.get("arguments_hash") == args_hash and prev.get("success"):
                return ToolExecutionResult(
                    tool_name=request.tool_name,
                    arguments_hash=args_hash,
                    success=True,
                    output=prev.get("output"),
                    cached=True,
                )

        if request.tool_name not in self._registry:
            self._emit_tool_event(
                tool_name=request.tool_name,
                event_type="TOOL_CALL_FAILED",
                status="failed",
                action_name=f"Invoke {request.tool_name}",
                error_code="UNKNOWN_TOOL",
                safe_output_summary=f"Unknown tool '{request.tool_name}'.",
            )
            return ToolExecutionResult(
                tool_name=request.tool_name,
                arguments_hash=args_hash,
                success=False,
                error=f"Unknown tool '{request.tool_name}'.",
            )

        schema, handler = self._registry[request.tool_name]
        try:
            validated = schema(**request.arguments).model_dump()
        except ValidationError as exc:
            logger.warning(f"Invalid arguments for tool '{request.tool_name}': {exc}")
            self._emit_tool_event(
                tool_name=request.tool_name,
                event_type="TOOL_CALL_FAILED",
                status="failed",
                action_name=f"Validate {request.tool_name} arguments",
                error_code="INVALID_TOOL_ARGUMENTS",
                safe_output_summary=f"Invalid tool arguments: {exc.errors()}",
            )
            return ToolExecutionResult(
                tool_name=request.tool_name,
                arguments_hash=args_hash,
                success=False,
                error=f"Invalid tool arguments: {exc.errors()}",
            )

        started_at = datetime.now(timezone.utc)
        t0 = time.perf_counter()
        self._emit_tool_event(
            tool_name=request.tool_name,
            event_type="TOOL_CALL_STARTED",
            status="running",
            action_name=f"Call tool {request.tool_name}",
            safe_input_summary=request.reason or f"args_keys={', '.join(sorted(validated.keys()))}",
            started_at=started_at,
        )
        try:
            output = handler(validated)
            duration_ms = (time.perf_counter() - t0) * 1000.0
            self._emit_tool_event(
                tool_name=request.tool_name,
                event_type="TOOL_CALL_COMPLETED",
                status="completed",
                action_name=f"Tool {request.tool_name} completed",
                safe_output_summary=str(output)[:220],
                started_at=started_at,
                completed_at=datetime.now(timezone.utc),
                duration_ms=duration_ms,
            )
            return ToolExecutionResult(
                tool_name=request.tool_name,
                arguments_hash=args_hash,
                success=True,
                output=output,
            )
        except Exception as exc:
            duration_ms = (time.perf_counter() - t0) * 1000.0
            logger.warning(f"Tool '{request.tool_name}' execution failed: {exc}")
            self._emit_tool_event(
                tool_name=request.tool_name,
                event_type="TOOL_CALL_FAILED",
                status="failed",
                action_name=f"Tool {request.tool_name} failed",
                error_code=type(exc).__name__,
                safe_output_summary=str(exc)[:220],
                started_at=started_at,
                completed_at=datetime.now(timezone.utc),
                duration_ms=duration_ms,
            )
            return ToolExecutionResult(
                tool_name=request.tool_name,
                arguments_hash=args_hash,
                success=False,
                error=str(exc),
            )

    @staticmethod
    def _emit_tool_event(**kwargs: Any) -> None:
        from app.services.agent_activity_service import (
            AgentActivityEventType,
            AgentActivityService,
            get_active_trace_context,
        )

        ctx = get_active_trace_context()
        if not ctx or not ctx.get("session_id"):
            return
        ev_type = AgentActivityEventType(kwargs.pop("event_type"))
        AgentActivityService.emit(
            session_id=ctx["session_id"],
            trace_id=ctx.get("trace_id"),
            parent_event_id=ctx.get("parent_event_id"),
            agent_name="ToolExecutor",
            node_name="execute_tool",
            event_type=ev_type,
            **kwargs,
        )
