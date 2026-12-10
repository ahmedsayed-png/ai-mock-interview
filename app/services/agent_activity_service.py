"""Centralized Agent Activity & LangGraph Execution Trace schema, broker, and persistence."""

import asyncio
import contextvars
import re
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Generator, List, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.database.connection import SessionLocal
from app.database.models.agent_activity import AgentActivityEvent

logger = get_logger(__name__)

_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9\-_\.]+"),
    re.compile(r"(?i)token\s+[A-Za-z0-9]+:[A-Za-z0-9]+"),
    re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
]


def sanitize_summary(text: Optional[str], max_len: int = 280) -> Optional[str]:
    """Redact secrets, tokens, emails, and truncate to a safe UI summary."""
    if text is None:
        return None
    cleaned = str(text).strip()
    if not cleaned:
        return None
    for pat in _SECRET_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


class AgentActivityEventType(str, Enum):
    GRAPH_STARTED = "GRAPH_STARTED"
    NODE_STARTED = "NODE_STARTED"
    NODE_COMPLETED = "NODE_COMPLETED"
    AGENT_THINKING = "AGENT_THINKING"
    DECISION_MADE = "DECISION_MADE"
    TOOL_CALL_STARTED = "TOOL_CALL_STARTED"
    TOOL_CALL_COMPLETED = "TOOL_CALL_COMPLETED"
    TOOL_CALL_FAILED = "TOOL_CALL_FAILED"
    ROUTE_SELECTED = "ROUTE_SELECTED"
    RETRY_STARTED = "RETRY_STARTED"
    FALLBACK_ACTIVATED = "FALLBACK_ACTIVATED"
    MEMORY_CHECKED = "MEMORY_CHECKED"
    QUESTION_SELECTED = "QUESTION_SELECTED"
    QUESTION_GENERATED = "QUESTION_GENERATED"
    ANSWER_EVALUATED = "ANSWER_EVALUATED"
    INTERVIEW_COMPLETED = "INTERVIEW_COMPLETED"
    GRAPH_FAILED = "GRAPH_FAILED"
    API_KEY_SELECTED = "API_KEY_SELECTED"
    API_REQUEST_STARTED = "API_REQUEST_STARTED"
    API_USAGE_RECORDED = "API_USAGE_RECORDED"
    API_BUDGET_WARNING = "API_BUDGET_WARNING"
    API_RATE_LIMITED = "API_RATE_LIMITED"
    API_KEY_COOLDOWN = "API_KEY_COOLDOWN"
    API_FAILOVER_STARTED = "API_FAILOVER_STARTED"
    API_PROVIDER_SWITCHED = "API_PROVIDER_SWITCHED"
    API_REQUEST_RECOVERED = "API_REQUEST_RECOVERED"
    API_REQUEST_FAILED = "API_REQUEST_FAILED"


class AgentActivityEventSchema(BaseModel):
    """Strict validated schema for Agent Activity & Execution Trace events."""

    model_config = ConfigDict(from_attributes=True)

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str = Field(..., min_length=1, max_length=36)
    trace_id: str = Field(..., min_length=1, max_length=36)
    parent_event_id: Optional[str] = None
    agent_name: str = Field(..., min_length=1, max_length=100)
    node_name: str = Field(..., min_length=1, max_length=100)
    event_type: AgentActivityEventType
    action_name: str = Field(..., min_length=1, max_length=120)
    status: str = Field(default="completed", max_length=30)
    safe_input_summary: Optional[str] = None
    safe_output_summary: Optional[str] = None
    decision_summary: Optional[str] = None
    selected_route: Optional[str] = None
    tool_name: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_ms: Optional[float] = None
    error_code: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


_trace_ctx: contextvars.ContextVar[Optional[Dict[str, Optional[str]]]] = contextvars.ContextVar(
    "agent_activity_trace_ctx", default=None
)


def get_active_trace_context() -> Optional[Dict[str, Optional[str]]]:
    """Return active trace context (session_id, trace_id, parent_event_id) if inside a traced run."""
    return _trace_ctx.get()


@contextmanager
def activity_trace_scope(
    session_id: Optional[str],
    trace_id: Optional[str] = None,
    parent_event_id: Optional[str] = None,
) -> Generator[Dict[str, Optional[str]], None, None]:
    """Bind trace context for LangGraph nodes, routers, and tools."""
    ctx = {
        "session_id": session_id,
        "trace_id": trace_id or str(uuid.uuid4()),
        "parent_event_id": parent_event_id,
    }
    token = _trace_ctx.set(ctx)
    try:
        yield ctx
    finally:
        _trace_ctx.reset(token)


class AgentActivityBroker:
    """Thread-safe in-memory pub/sub broker pushing live events to asyncio SSE queues."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: Dict[str, List[Tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}

    def subscribe(
        self, session_id: str, loop: asyncio.AbstractEventLoop
    ) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=256)
        with self._lock:
            self._subscribers.setdefault(session_id, []).append((loop, q))
        return q

    def unsubscribe(self, session_id: str, q: asyncio.Queue) -> None:
        with self._lock:
            subs = self._subscribers.get(session_id, [])
            self._subscribers[session_id] = [(lp, sq) for lp, sq in subs if sq is not q]
            if not self._subscribers[session_id]:
                self._subscribers.pop(session_id, None)

    def publish(self, session_id: str, event_payload: Dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subscribers.get(session_id, []))
        for loop, q in subs:
            try:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(self._put_nonblocking, q, event_payload)
            except Exception:
                pass

    @staticmethod
    def _put_nonblocking(q: asyncio.Queue, payload: Dict[str, Any]) -> None:
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            try:
                q.get_nowait()
                q.put_nowait(payload)
            except Exception:
                pass


activity_broker = AgentActivityBroker()

TRACKED_AGENTS = [
    "InterviewPlanner",
    "IntentClassifier",
    "TechnicalEvaluator",
    "CommunicationEvaluator",
    "ScoreOptimizer",
    "FollowUpGenerator",
    "AdaptiveInterviewer",
    "ToolExecutor",
    "MemoryChecker",
    "ReportGenerator",
]


def redact_for_candidate(event: Dict[str, Any]) -> Dict[str, Any]:
    """Return candidate-safe view of an activity event without internal diagnostics."""
    safe = dict(event)
    if safe.get("error_code"):
        safe["error_code"] = "EXECUTION_NOTICE"
    return safe


class AgentActivityService:
    """Validates, publishes, persists, and queries Agent Activity & Execution Trace events."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db

    @staticmethod
    def emit(
        *,
        session_id: Optional[str],
        agent_name: str,
        node_name: str,
        event_type: AgentActivityEventType,
        action_name: str,
        status: str = "completed",
        trace_id: Optional[str] = None,
        parent_event_id: Optional[str] = None,
        safe_input_summary: Optional[str] = None,
        safe_output_summary: Optional[str] = None,
        decision_summary: Optional[str] = None,
        selected_route: Optional[str] = None,
        tool_name: Optional[str] = None,
        started_at: Optional[datetime] = None,
        completed_at: Optional[datetime] = None,
        duration_ms: Optional[float] = None,
        error_code: Optional[str] = None,
        db: Optional[Session] = None,
    ) -> Optional[AgentActivityEventSchema]:
        """Validate, broadcast over SSE, and persist an execution event without ever failing the caller."""
        ctx = get_active_trace_context() or {}
        resolved_session = (session_id or ctx.get("session_id") or "").strip()
        if not resolved_session:
            return None
        resolved_trace = (trace_id or ctx.get("trace_id") or str(uuid.uuid4())).strip()
        resolved_parent = parent_event_id if parent_event_id is not None else ctx.get("parent_event_id")

        now = datetime.now(timezone.utc)
        try:
            schema = AgentActivityEventSchema(
                session_id=resolved_session,
                trace_id=resolved_trace,
                parent_event_id=resolved_parent,
                agent_name=agent_name[:100],
                node_name=node_name[:100],
                event_type=event_type,
                action_name=action_name[:120],
                status=status[:30],
                safe_input_summary=sanitize_summary(safe_input_summary),
                safe_output_summary=sanitize_summary(safe_output_summary),
                decision_summary=sanitize_summary(decision_summary),
                selected_route=selected_route[:100] if selected_route else None,
                tool_name=tool_name[:100] if tool_name else None,
                started_at=started_at or now,
                completed_at=completed_at or (now if status != "running" else None),
                duration_ms=round(float(duration_ms), 2) if duration_ms is not None else None,
                error_code=error_code[:80] if error_code else None,
                created_at=now,
            )
        except Exception as exc:
            logger.debug(f"Skipped invalid AgentActivityEvent: {exc}")
            return None

        payload = schema.model_dump(mode="json")
        try:
            activity_broker.publish(resolved_session, payload)
        except Exception:
            pass

        own_session = db is None
        session_db: Optional[Session] = None
        try:
            session_db = db or SessionLocal()
            row = AgentActivityEvent(
                event_id=schema.event_id,
                session_id=schema.session_id,
                trace_id=schema.trace_id,
                parent_event_id=schema.parent_event_id,
                agent_name=schema.agent_name,
                node_name=schema.node_name,
                event_type=schema.event_type.value,
                action_name=schema.action_name,
                status=schema.status,
                safe_input_summary=schema.safe_input_summary,
                safe_output_summary=schema.safe_output_summary,
                decision_summary=schema.decision_summary,
                selected_route=schema.selected_route,
                tool_name=schema.tool_name,
                started_at=schema.started_at,
                completed_at=schema.completed_at,
                duration_ms=schema.duration_ms,
                error_code=schema.error_code,
                created_at=schema.created_at,
            )
            session_db.add(row)
            session_db.commit()
        except Exception as exc:
            if session_db is not None:
                try:
                    session_db.rollback()
                except Exception:
                    pass
            logger.debug(f"AgentActivityEvent persistence skipped safely: {exc}")
        finally:
            if own_session and session_db is not None:
                try:
                    session_db.close()
                except Exception:
                    pass
        return schema

    def list_session_events(
        self,
        session_id: str,
        *,
        agent_name: Optional[str] = None,
        event_type: Optional[str] = None,
        status: Optional[str] = None,
        tool_name: Optional[str] = None,
        q: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> Tuple[List[AgentActivityEvent], int]:
        if not self.db:
            return [], 0
        query = self.db.query(AgentActivityEvent).filter(
            AgentActivityEvent.session_id == session_id
        )
        if agent_name:
            query = query.filter(AgentActivityEvent.agent_name == agent_name)
        if event_type:
            query = query.filter(AgentActivityEvent.event_type == event_type)
        if status:
            query = query.filter(AgentActivityEvent.status == status)
        if tool_name:
            query = query.filter(AgentActivityEvent.tool_name == tool_name)
        if since:
            query = query.filter(AgentActivityEvent.created_at >= since)
        if until:
            query = query.filter(AgentActivityEvent.created_at <= until)
        if q and q.strip():
            like = f"%{q.strip()}%"
            query = query.filter(
                or_(
                    AgentActivityEvent.action_name.ilike(like),
                    AgentActivityEvent.decision_summary.ilike(like),
                    AgentActivityEvent.safe_output_summary.ilike(like),
                    AgentActivityEvent.safe_input_summary.ilike(like),
                    AgentActivityEvent.agent_name.ilike(like),
                    AgentActivityEvent.node_name.ilike(like),
                )
            )
        total = query.count()
        rows = (
            query.order_by(AgentActivityEvent.created_at.asc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return rows, total

    def get_trace_events(self, session_id: str, trace_id: str) -> List[AgentActivityEvent]:
        if not self.db:
            return []
        return (
            self.db.query(AgentActivityEvent)
            .filter(
                AgentActivityEvent.session_id == session_id,
                AgentActivityEvent.trace_id == trace_id,
            )
            .order_by(AgentActivityEvent.created_at.asc())
            .all()
        )

    def get_session_metrics(self, session_id: str) -> Dict[str, Any]:
        rows, _ = self.list_session_events(session_id, limit=1000)
        node_completed = [r for r in rows if r.event_type == AgentActivityEventType.NODE_COMPLETED.value]
        tool_completed = [r for r in rows if r.event_type == AgentActivityEventType.TOOL_CALL_COMPLETED.value]
        tool_failed = [r for r in rows if r.event_type == AgentActivityEventType.TOOL_CALL_FAILED.value]
        retries = [r for r in rows if r.event_type == AgentActivityEventType.RETRY_STARTED.value]
        fallbacks = [r for r in rows if r.event_type == AgentActivityEventType.FALLBACK_ACTIVATED.value]

        node_durations = [r.duration_ms for r in node_completed if r.duration_ms is not None]
        avg_node_ms = round(sum(node_durations) / len(node_durations), 2) if node_durations else 0.0
        total_graph_ms = round(sum(node_durations), 2) if node_durations else 0.0

        tool_total = len(tool_completed) + len(tool_failed)
        tool_success_rate = round((len(tool_completed) / tool_total) * 100.0, 1) if tool_total else 100.0
        tool_failure_rate = round((len(tool_failed) / tool_total) * 100.0, 1) if tool_total else 0.0

        agent_counts: Dict[str, int] = {}
        node_max_ms: Dict[str, float] = {}
        agent_statuses: Dict[str, str] = {a: "idle" for a in TRACKED_AGENTS}

        for r in rows:
            agent_counts[r.agent_name] = agent_counts.get(r.agent_name, 0) + 1
            if r.duration_ms is not None and r.event_type == AgentActivityEventType.NODE_COMPLETED.value:
                prev = node_max_ms.get(r.node_name, 0.0)
                if r.duration_ms > prev:
                    node_max_ms[r.node_name] = round(r.duration_ms, 2)
            if r.status in ("running", "completed", "failed", "waiting"):
                agent_statuses[r.agent_name] = r.status

        most_frequent = sorted(
            [{"agent_name": k, "count": v} for k, v in agent_counts.items()],
            key=lambda x: x["count"],
            reverse=True,
        )[:5]
        slowest_nodes = sorted(
            [{"node_name": k, "duration_ms": v} for k, v in node_max_ms.items()],
            key=lambda x: x["duration_ms"],
            reverse=True,
        )[:5]

        latest = rows[-1] if rows else None
        success_ops = sum(1 for r in rows if r.status == "completed")
        failed_ops = sum(1 for r in rows if r.status == "failed")

        return {
            "session_id": session_id,
            "total_events": len(rows),
            "executed_nodes": len(node_completed),
            "tool_calls_count": tool_total,
            "tool_success_count": len(tool_completed),
            "tool_failure_count": len(tool_failed),
            "tool_success_rate": tool_success_rate,
            "tool_failure_rate": tool_failure_rate,
            "successful_operations": success_ops,
            "failed_operations": failed_ops,
            "retry_count": len(retries),
            "fallback_count": len(fallbacks),
            "avg_node_duration_ms": avg_node_ms,
            "total_graph_duration_ms": total_graph_ms,
            "active_agent": latest.agent_name if latest and latest.status == "running" else None,
            "current_node": latest.node_name if latest else None,
            "overall_status": (
                "completed"
                if any(r.event_type == AgentActivityEventType.INTERVIEW_COMPLETED.value for r in rows)
                else ("failed" if latest and latest.event_type == AgentActivityEventType.GRAPH_FAILED.value else ("running" if latest and latest.status == "running" else ("idle" if not rows else "active")))
            ),
            "agent_statuses": agent_statuses,
            "most_frequent_agents": most_frequent,
            "slowest_nodes": slowest_nodes,
        }
