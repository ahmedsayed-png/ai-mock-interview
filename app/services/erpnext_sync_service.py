import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import IdempotencyStore
from app.core.security import record_audit_event
from app.database.models.erpnext_sync import ErpNextSyncRecord
from app.database.models.governance import HumanApprovalRequest
from app.database.models.interview_session import InterviewSession
from app.integrations.erpnext.client import ERPNextClient

logger = get_logger(__name__)


class ERPNextSyncService:
    """Idempotent ERPNext recruitment synchronization with Human-in-the-Loop approval."""

    def __init__(self, db: Session, client: Optional[ERPNextClient] = None):
        self.db = db
        self.client = client or ERPNextClient()

    def get_or_create_sync_record(self, session: InterviewSession) -> ErpNextSyncRecord:
        existing = (
            self.db.query(ErpNextSyncRecord)
            .filter(ErpNextSyncRecord.session_id == session.id)
            .first()
        )
        if existing:
            return existing

        idem_key = IdempotencyStore.derive_key("erpnext_sync", session.id)
        record = ErpNextSyncRecord(
            id=str(uuid.uuid4()),
            session_id=session.id,
            idempotency_key=idem_key,
            job_opening_id=session.erpnext_job_opening,
            job_applicant_id=session.erpnext_job_applicant,
            assessment_docname=session.erpnext_assessment_id,
            interview_round=session.erpnext_interview_round,
            interview_docname=session.erpnext_interview_id,
            sync_status="pending",
            approval_status="pending" if settings.REQUIRE_HUMAN_APPROVAL_FOR_ERPNEXT else "not_required",
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def sync_completed_session(
        self,
        session: InterviewSession,
        actor: str = "system",
        force_approve_official_interview: bool = False,
    ) -> ErpNextSyncRecord:
        """Synchronize completed interview results to ERPNext without creating duplicates."""
        record = self.get_or_create_sync_record(session)

        if not self.client.is_configured:
            record.sync_status = "skipped_unconfigured"
            session.erpnext_sync_status = "skipped_unconfigured"
            self.db.commit()
            record_audit_event(
                self.db,
                event_type="erpnext_sync",
                action="sync_skipped",
                actor=actor,
                session_id=session.id,
                status_str="skipped",
                details={"reason": "ERPNext credentials/URL not configured"},
            )
            return record

        try:
            # 1. Ensure Job Applicant exists
            applicant_id = record.job_applicant_id or session.erpnext_job_applicant
            if not applicant_id:
                applicant_doc = self.client.find_or_create_job_applicant(
                    applicant_name=session.candidate_name,
                    email_id=session.candidate_email,
                    job_opening=session.erpnext_job_opening,
                )
                applicant_id = applicant_doc.get("name")
                record.job_applicant_id = applicant_id
                session.erpnext_job_applicant = applicant_id

            if not applicant_id:
                record.sync_status = "failed"
                record.last_error = "Could not resolve or create ERPNext Job Applicant."
                record.retry_count += 1
                session.erpnext_sync_status = "failed"
                self.db.commit()
                return record

            # 2. Create or update AI Mock Interview Assessment (idempotent by session_id)
            report = session.report
            tech_score = float(report.technical_score or 0.0) if report else 0.0
            comm_score = float(report.communication_score or 0.0) if report else 0.0
            overall_score = float(report.overall_score or 0.0) if report else 0.0
            qa_payload = [
                {
                    "question_id": a.question_id,
                    "answer": a.candidate_answer,
                    "technical_score": a.technical_score,
                    "communication_score": a.communication_score,
                    "average_score": a.average_score,
                    "status": a.answer_status,
                }
                for a in (session.answers or [])
            ]

            assessment_payload = {
                "job_applicant": applicant_id,
                "job_opening": session.erpnext_job_opening or "",
                "interview_session_id": session.id,
                "interview_date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                "interview_status": "Completed",
                "technical_score": tech_score,
                "communication_score": comm_score,
                "overall_score": overall_score,
                "skills_assessment": f"Role: {session.job_role} ({session.experience_level})",
                "questions_and_answers": json.dumps(qa_payload, indent=2),
                "ai_evaluation": f"Evaluated {len(qa_payload)} responses.",
                "final_interview_report": (report.full_report if report and report.full_report else ""),
            }
            assessment_doc = self.client.create_or_update_assessment(session.id, assessment_payload)
            assessment_id = assessment_doc.get("name") or record.assessment_docname
            record.assessment_docname = assessment_id
            session.erpnext_assessment_id = assessment_id

            # 3. Match configured Interview Round for Official Interview
            matched_round = self.client.match_interview_round(session.job_role)
            if matched_round and matched_round.get("name"):
                round_name = matched_round["name"]
                record.interview_round = round_name
                session.erpnext_interview_round = round_name

                # Human-in-the-Loop gate for consequential official Interview creation
                needs_approval = (
                    settings.REQUIRE_HUMAN_APPROVAL_FOR_ERPNEXT
                    and not force_approve_official_interview
                    and record.approval_status != "approved"
                )
                if needs_approval:
                    self._ensure_pending_approval(
                        session=session,
                        applicant_id=applicant_id,
                        round_name=round_name,
                        assessment_id=assessment_id,
                        overall_score=overall_score,
                        actor=actor,
                    )
                    record.approval_status = "pending"
                    record.sync_status = "awaiting_approval"
                    session.erpnext_sync_status = "awaiting_approval"
                else:
                    interview_doc = self.client.create_official_interview(
                        job_applicant=applicant_id,
                        interview_round=round_name,
                        job_opening=session.erpnext_job_opening,
                        assessment_id=assessment_id,
                        overall_score=overall_score,
                    )
                    interview_id = interview_doc.get("name") or record.interview_docname
                    record.interview_docname = interview_id
                    session.erpnext_interview_id = interview_id
                    record.sync_status = "synced"
                    session.erpnext_sync_status = "synced"
            else:
                record.sync_status = "synced"
                session.erpnext_sync_status = "synced"

            record.last_synced_at = datetime.now(timezone.utc)
            record.last_error = None
            self.db.commit()
            self.db.refresh(record)

            record_audit_event(
                self.db,
                event_type="erpnext_sync",
                action="sync_completed",
                actor=actor,
                session_id=session.id,
                resource_type="ErpNextSyncRecord",
                resource_id=record.id,
                status_str=record.sync_status,
                details={
                    "job_applicant": record.job_applicant_id,
                    "assessment": record.assessment_docname,
                    "interview": record.interview_docname,
                },
            )
            return record
        except Exception as exc:
            logger.error(f"ERPNext sync failed for session {session.id}: {exc}", exc_info=True)
            record.sync_status = "failed"
            record.retry_count += 1
            record.last_error = str(exc)
            session.erpnext_sync_status = "failed"
            self.db.commit()
            record_audit_event(
                self.db,
                event_type="erpnext_sync",
                action="sync_failed",
                actor=actor,
                session_id=session.id,
                status_str="failed",
                details={"error": str(exc)},
            )
            return record

    def _ensure_pending_approval(
        self,
        session: InterviewSession,
        applicant_id: str,
        round_name: str,
        assessment_id: Optional[str],
        overall_score: float,
        actor: str,
    ) -> HumanApprovalRequest:
        existing = (
            self.db.query(HumanApprovalRequest)
            .filter(
                HumanApprovalRequest.session_id == session.id,
                HumanApprovalRequest.action_type == "create_official_interview",
                HumanApprovalRequest.status == "pending",
            )
            .first()
        )
        if existing:
            return existing

        req = HumanApprovalRequest(
            id=str(uuid.uuid4()),
            session_id=session.id,
            action_type="create_official_interview",
            target_doctype="Interview",
            payload={
                "job_applicant": applicant_id,
                "job_opening": session.erpnext_job_opening,
                "interview_round": round_name,
                "assessment_id": assessment_id,
                "overall_score": overall_score,
            },
            status="pending",
            requested_by=actor,
        )
        self.db.add(req)
        self.db.commit()
        self.db.refresh(req)
        return req

    def decide_approval(
        self,
        approval_id: str,
        approve: bool,
        reviewer: str,
        notes: Optional[str] = None,
    ) -> HumanApprovalRequest:
        req = self.db.query(HumanApprovalRequest).filter(HumanApprovalRequest.id == approval_id).first()
        if not req:
            raise ValueError(f"Approval request '{approval_id}' not found.")

        req.status = "approved" if approve else "rejected"
        req.reviewed_by = reviewer
        req.review_notes = notes
        req.reviewed_at = datetime.now(timezone.utc)
        self.db.commit()

        session = self.db.query(InterviewSession).filter(InterviewSession.id == req.session_id).first()
        record = self.db.query(ErpNextSyncRecord).filter(ErpNextSyncRecord.session_id == req.session_id).first()

        if record:
            record.approval_status = req.status
            if approve:
                record.approved_by = reviewer
                record.approved_at = req.reviewed_at
            else:
                record.sync_status = "rejected"
                if session:
                    session.erpnext_sync_status = "rejected"
            self.db.commit()

        if approve and session:
            self.sync_completed_session(session, actor=reviewer, force_approve_official_interview=True)

        record_audit_event(
            self.db,
            event_type="human_approval",
            action="approve" if approve else "reject",
            actor=reviewer,
            session_id=req.session_id,
            resource_type="HumanApprovalRequest",
            resource_id=req.id,
            status_str=req.status,
            details={"notes": notes},
        )
        self.db.refresh(req)
        return req
