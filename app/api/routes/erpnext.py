from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.security import ActorContext, require_permission
from app.database.connection import get_db
from app.database.models.erpnext_sync import ErpNextSyncRecord
from app.database.repositories.interview_repository import InterviewRepository
from app.integrations.erpnext.client import ERPNextClient
from app.services.erpnext_sync_service import ERPNextSyncService

router = APIRouter(prefix="/erpnext", tags=["ERPNext Recruitment"])


class ERPNextSyncResponse(BaseModel):
    session_id: str
    sync_status: str
    approval_status: str
    job_opening_id: Optional[str] = None
    job_applicant_id: Optional[str] = None
    assessment_docname: Optional[str] = None
    interview_round: Optional[str] = None
    interview_docname: Optional[str] = None
    retry_count: int = 0
    last_error: Optional[str] = None


@router.get("/job-openings", summary="List open ERPNext Job Openings")
def list_job_openings(
    status_filter: str = Query(default="Open", alias="status"),
    actor: ActorContext = Depends(require_permission("erpnext:read")),
) -> Dict[str, Any]:
    client = ERPNextClient()
    if not client.is_configured:
        return {"configured": False, "items": []}
    items = client.list_job_openings(status=status_filter)
    return {"configured": True, "items": items}


@router.post("/sync/{session_id}", response_model=ERPNextSyncResponse, summary="Synchronize completed session to ERPNext")
def sync_session_to_erpnext(
    session_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("erpnext:sync")),
) -> ERPNextSyncResponse:
    repo = InterviewRepository(db)
    session = repo.get_session_by_id(session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Session '{session_id}' not found.")

    svc = ERPNextSyncService(db)
    record = svc.sync_completed_session(session, actor=actor.actor)
    return ERPNextSyncResponse(
        session_id=record.session_id,
        sync_status=record.sync_status,
        approval_status=record.approval_status,
        job_opening_id=record.job_opening_id,
        job_applicant_id=record.job_applicant_id,
        assessment_docname=record.assessment_docname,
        interview_round=record.interview_round,
        interview_docname=record.interview_docname,
        retry_count=record.retry_count,
        last_error=record.last_error,
    )


@router.get("/status/{session_id}", response_model=ERPNextSyncResponse, summary="Get ERPNext sync status for session")
def get_sync_status(
    session_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("erpnext:read")),
) -> ERPNextSyncResponse:
    record = db.query(ErpNextSyncRecord).filter(ErpNextSyncRecord.session_id == session_id).first()
    if not record:
        return ERPNextSyncResponse(
            session_id=session_id,
            sync_status="not_synced",
            approval_status="not_required",
        )
    return ERPNextSyncResponse(
        session_id=record.session_id,
        sync_status=record.sync_status,
        approval_status=record.approval_status,
        job_opening_id=record.job_opening_id,
        job_applicant_id=record.job_applicant_id,
        assessment_docname=record.assessment_docname,
        interview_round=record.interview_round,
        interview_docname=record.interview_docname,
        retry_count=record.retry_count,
        last_error=record.last_error,
    )
