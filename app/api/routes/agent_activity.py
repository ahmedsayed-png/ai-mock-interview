"""Real-time SSE and historical query endpoints for Agent Activity & Execution Trace."""

import asyncio
import json
from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.security import ActorContext, Role, enforce_session_ownership, require_permission
from app.database.connection import get_db
from app.database.repositories.interview_repository import InterviewRepository
from app.services.agent_activity_service import (
    AgentActivityEventSchema,
    AgentActivityService,
    activity_broker,
    redact_for_candidate,
)

router = APIRouter(prefix="/agent-activity", tags=["Agent Activity"])


def _authorize_session(db: Session, session_id: str, actor: ActorContext):
    repo = InterviewRepository(db)
    session = repo.get_session_by_id(session_id)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Interview session '{session_id}' not found.",
        )
    enforce_session_ownership(actor, session)
    return session


def _serialize_event(ev: Any, actor: ActorContext) -> Dict[str, Any]:
    data = AgentActivityEventSchema.model_validate(ev).model_dump(mode="json")
    if actor.role == Role.CANDIDATE:
        return redact_for_candidate(data)
    return data


@router.get(
    "/sessions/{session_id}/events",
    summary="List persisted Agent Activity events for an authorized session",
)
def list_session_activity_events(
    session_id: str,
    agent_name: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    tool_name: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    since: Optional[datetime] = Query(default=None),
    until: Optional[datetime] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("interview:read_own")),
) -> Dict[str, Any]:
    _authorize_session(db, session_id, actor)
    svc = AgentActivityService(db)
    rows, total = svc.list_session_events(
        session_id,
        agent_name=agent_name,
        event_type=event_type,
        status=status_filter,
        tool_name=tool_name,
        q=q,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )
    return {
        "session_id": session_id,
        "items": [_serialize_event(r, actor) for r in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/sessions/{session_id}/traces/{trace_id}",
    summary="Retrieve all events belonging to a single execution trace",
)
def get_session_trace(
    session_id: str,
    trace_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("interview:read_own")),
) -> Dict[str, Any]:
    _authorize_session(db, session_id, actor)
    rows = AgentActivityService(db).get_trace_events(session_id, trace_id)
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trace '{trace_id}' not found for session '{session_id}'.",
        )
    return {
        "session_id": session_id,
        "trace_id": trace_id,
        "items": [_serialize_event(r, actor) for r in rows],
        "total": len(rows),
    }


@router.get(
    "/sessions/{session_id}/metrics",
    summary="Retrieve summarized Agent Activity observability metrics and agent statuses",
)
def get_session_activity_metrics(
    session_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("interview:read_own")),
) -> Dict[str, Any]:
    _authorize_session(db, session_id, actor)
    return AgentActivityService(db).get_session_metrics(session_id)


@router.get(
    "/sessions/{session_id}/stream",
    summary="Subscribe to live Agent Activity SSE stream for an authorized session",
)
async def stream_session_activity(
    session_id: str,
    request: Request,
    since_event_id: Optional[str] = Query(default=None),
    last_event_id: Optional[str] = Header(default=None, alias="Last-Event-ID"),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("interview:read_own")),
) -> StreamingResponse:
    _authorize_session(db, session_id, actor)

    svc = AgentActivityService(db)
    initial_rows, _ = svc.list_session_events(session_id, limit=250)
    initial_payloads = [_serialize_event(r, actor) for r in initial_rows]

    resume_id = since_event_id or last_event_id
    seen_ids: set[str] = set()
    if resume_id:
        for idx, item in enumerate(initial_payloads):
            seen_ids.add(item["event_id"])
            if item["event_id"] == resume_id:
                initial_payloads = initial_payloads[idx + 1 :]
                break
        else:
            seen_ids.clear()

    loop = asyncio.get_running_loop()
    queue = activity_broker.subscribe(session_id, loop)

    async def event_generator():
        try:
            for item in initial_payloads:
                eid = item["event_id"]
                seen_ids.add(eid)
                yield f"id: {eid}\nevent: agent_activity\ndata: {json.dumps(item)}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    live_item = await asyncio.wait_for(queue.get(), timeout=15.0)
                    eid = live_item.get("event_id")
                    if not eid or eid in seen_ids:
                        continue
                    seen_ids.add(eid)
                    payload = redact_for_candidate(live_item) if actor.role == Role.CANDIDATE else live_item
                    yield f"id: {eid}\nevent: agent_activity\ndata: {json.dumps(payload)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            activity_broker.unsubscribe(session_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
