from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.observability import evaluate_governance_thresholds
from app.core.security import ActorContext, require_permission
from app.database.connection import get_db
from app.database.models.governance import AuditLog, HumanApprovalRequest, LLMUsageMetric
from app.services.erpnext_sync_service import ERPNextSyncService

router = APIRouter(tags=["Governance & Observability"])


class ApprovalDecisionRequest(BaseModel):
    approve: bool
    notes: Optional[str] = None


@router.get("/approvals", summary="List human-in-the-loop approval requests")
def list_approvals(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("audit:read")),
) -> Dict[str, Any]:
    q = db.query(HumanApprovalRequest)
    if status_filter:
        q = q.filter(HumanApprovalRequest.status == status_filter)
    rows = q.order_by(HumanApprovalRequest.created_at.desc()).limit(100).all()
    return {
        "items": [
            {
                "id": r.id,
                "session_id": r.session_id,
                "action_type": r.action_type,
                "target_doctype": r.target_doctype,
                "payload": r.payload,
                "status": r.status,
                "requested_by": r.requested_by,
                "reviewed_by": r.reviewed_by,
                "review_notes": r.review_notes,
                "created_at": r.created_at,
                "reviewed_at": r.reviewed_at,
            }
            for r in rows
        ]
    }


@router.post("/approvals/{approval_id}/decide", summary="Approve or reject a pending recruitment action")
def decide_approval(
    approval_id: str,
    body: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("approval:decide")),
) -> Dict[str, Any]:
    svc = ERPNextSyncService(db)
    try:
        req = svc.decide_approval(
            approval_id=approval_id,
            approve=body.approve,
            reviewer=actor.actor,
            notes=body.notes,
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))
    return {
        "id": req.id,
        "session_id": req.session_id,
        "status": req.status,
        "reviewed_by": req.reviewed_by,
        "reviewed_at": req.reviewed_at,
    }


@router.get("/audit-logs", summary="Query unified audit logs")
def list_audit_logs(
    session_id: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("audit:read")),
) -> Dict[str, Any]:
    q = db.query(AuditLog)
    if session_id:
        q = q.filter(AuditLog.session_id == session_id)
    if event_type:
        q = q.filter(AuditLog.event_type == event_type)
    rows = q.order_by(AuditLog.created_at.desc()).limit(limit).all()
    return {
        "items": [
            {
                "id": r.id,
                "event_type": r.event_type,
                "actor": r.actor,
                "session_id": r.session_id,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "action": r.action,
                "status": r.status,
                "details": r.details,
                "correlation_id": r.correlation_id,
                "created_at": r.created_at,
            }
            for r in rows
        ]
    }


@router.get("/metrics/llm", summary="Get aggregated LLM token, cost, and iteration metrics")
def get_llm_metrics(
    session_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("metrics:read")),
) -> Dict[str, Any]:
    q = db.query(LLMUsageMetric)
    if session_id:
        q = q.filter(LLMUsageMetric.session_id == session_id)
    rows = q.order_by(LLMUsageMetric.created_at.desc()).limit(200).all()
    total_tokens = sum(r.total_tokens for r in rows)
    total_cost = round(sum(r.estimated_cost_usd for r in rows), 6)
    avg_latency = round(sum(r.latency_ms for r in rows) / len(rows), 2) if rows else 0.0
    gov_eval = evaluate_governance_thresholds(rows)
    return {
        "summary": {
            "total_calls": len(rows),
            "total_tokens": total_tokens,
            "total_estimated_cost_usd": total_cost,
            "average_latency_ms": avg_latency,
            "daily_cost_usd": gov_eval["daily_cost_usd"],
        },
        "thresholds": gov_eval["thresholds"],
        "alerts": gov_eval["alerts"],
        "items": [
            {
                "id": r.id,
                "session_id": r.session_id,
                "agent_name": r.agent_name,
                "model_name": r.model_name,
                "total_tokens": r.total_tokens,
                "estimated_cost_usd": r.estimated_cost_usd,
                "iterations": r.iterations,
                "latency_ms": r.latency_ms,
                "status": r.status,
                "created_at": r.created_at,
            }
            for r in rows
        ],
    }
