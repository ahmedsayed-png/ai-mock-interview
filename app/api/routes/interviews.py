from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.agents.planner import PlannerError
from app.api.schemas.interview import (
    CandidateMessageRequest,
    CandidateMessageResponse,
    InterviewCreateRequest,
    InterviewDetailResponse,
    InterviewHistoryResponse,
    InterviewListResponse,
    InterviewPlanSummaryResponse,
    InterviewQuestionResponse,
    InterviewSessionResponse,
)
from app.api.routes.reports import to_evaluation_report_response
from app.api.schemas.report import EvaluationReportResponse
from app.core.logging import get_logger
from app.core.security import (
    ActorContext,
    Role,
    enforce_session_ownership,
    get_current_actor,
    require_permission,
)
from app.database.connection import get_db
from app.database.repositories.interview_repository import InterviewRepository
from app.services.interview_service import (
    ERPNextUnavailableError,
    InterviewService,
    InvalidJobOpeningError,
)
from app.services.session_service import SessionService

logger = get_logger(__name__)

router = APIRouter(prefix="/interviews", tags=["Interviews"])


def get_interview_service(db: Session = Depends(get_db)) -> InterviewService:
    """Dependency injection helper for InterviewService."""
    repository = InterviewRepository(db)
    return InterviewService(repository=repository)


def get_session_service(db: Session = Depends(get_db)) -> SessionService:
    """Dependency injection helper for SessionService."""
    repository = InterviewRepository(db)
    return SessionService(repository=repository)


def _get_authorized_session(
    session_id: str,
    service: SessionService,
    actor: ActorContext,
):
    """Fetch session and enforce server-side ownership."""
    session = service.get_session(session_id)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Interview session '{session_id}' not found.",
        )
    enforce_session_ownership(actor, session)
    return session


@router.post(
    "",
    response_model=InterviewSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create and plan a new mock interview",
    description="Initiate an interview session, generate a structured interview plan using Gemini, and prepare the session.",
)
def create_interview(
    request: InterviewCreateRequest,
    service: InterviewService = Depends(get_interview_service),
    actor: ActorContext = Depends(require_permission("interview:create")),
) -> InterviewSessionResponse:
    try:
        session = service.create_and_plan_interview(request, actor=actor)

        plan_summary = None
        if session.interview_plan:
            plan = session.interview_plan
            plan_summary = InterviewPlanSummaryResponse(
                total_questions=len(plan.get("questions", [])),
                target_skills=plan.get("target_skills", []),
                summary=plan.get("summary", ""),
                estimated_duration_minutes=plan.get("estimated_duration_minutes"),
            )

        return InterviewSessionResponse(
            session_id=session.id,
            candidate_name=session.candidate_name,
            job_role=session.job_role,
            experience_level=session.experience_level,
            interview_type=session.interview_type,
            language=session.language,
            number_of_questions=session.number_of_questions,
            interview_duration=session.interview_duration,
            interview_status=session.interview_status,
            plan_summary=plan_summary,
            candidate_email=session.candidate_email,
            erpnext_job_opening=session.erpnext_job_opening,
            erpnext_job_applicant=session.erpnext_job_applicant,
            erpnext_assessment_id=session.erpnext_assessment_id,
            erpnext_interview_id=session.erpnext_interview_id,
            erpnext_sync_status=session.erpnext_sync_status,
            created_at=session.created_at,
        )
    except InvalidJobOpeningError as err:
        logger.warning(f"Invalid Job Opening rejected: {err}")
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(err),
        )
    except ERPNextUnavailableError as err:
        logger.error(f"ERPNext unavailable during interview creation: {err}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(err),
        )
    except PlannerError as err:
        logger.error(f"Interview planning failed: {err}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Interview planning engine error: {str(err)}",
        )
    except Exception as err:
        logger.error(f"Unexpected error creating interview: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create and plan interview session.",
        )


@router.get(
    "",
    response_model=InterviewListResponse,
    status_code=status.HTTP_200_OK,
    summary="List interview sessions",
    description="Retrieve paginated list of interview sessions with optional status and candidate name filtering.",
)
def list_interviews(
    limit: int = Query(default=20, ge=1, le=100, description="Page limit"),
    offset: int = Query(default=0, ge=0, description="Page offset"),
    status: Optional[str] = Query(default=None, description="Filter by status (planned, in_progress, completed)"),
    candidate_name: Optional[str] = Query(default=None, description="Search candidate name"),
    service: SessionService = Depends(get_session_service),
    actor: ActorContext = Depends(get_current_actor),
) -> InterviewListResponse:
    sessions, total = service.list_sessions(
        limit=limit,
        offset=offset,
        status=status,
        candidate_name=candidate_name,
    )
    if actor.role == Role.CANDIDATE:
        if actor.authenticated:
            actor_norm = actor.actor.strip().lower()
            sessions = [
                s for s in sessions
                if isinstance(s.interview_plan, dict)
                and isinstance(s.interview_plan.get("_identity"), dict)
                and s.interview_plan["_identity"].get("authenticated") is True
                and str(s.interview_plan["_identity"].get("actor_id", "")).strip().lower() == actor_norm
            ]
            total = len(sessions)
        else:
            sessions = [
                s for s in sessions
                if not (
                    isinstance(s.interview_plan, dict)
                    and isinstance(s.interview_plan.get("_identity"), dict)
                    and s.interview_plan["_identity"].get("authenticated") is True
                )
            ]
            total = len(sessions)

    items = [
        InterviewSessionResponse(
            session_id=s.id,
            candidate_name=s.candidate_name,
            job_role=s.job_role,
            experience_level=s.experience_level,
            interview_type=s.interview_type,
            language=s.language,
            number_of_questions=s.number_of_questions,
            interview_duration=s.interview_duration,
            interview_status=s.interview_status,
            candidate_email=s.candidate_email,
            erpnext_job_opening=s.erpnext_job_opening,
            erpnext_job_applicant=s.erpnext_job_applicant,
            erpnext_assessment_id=s.erpnext_assessment_id,
            erpnext_interview_id=s.erpnext_interview_id,
            erpnext_sync_status=s.erpnext_sync_status,
            created_at=s.created_at,
        )
        for s in sessions
    ]

    return InterviewListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{session_id}",
    response_model=InterviewDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get interview session details and plan",
    description="Retrieve full details of an interview session, including the complete generated plan and planned questions.",
)
def get_interview(
    session_id: str,
    service: InterviewService = Depends(get_interview_service),
    actor: ActorContext = Depends(get_current_actor),
) -> InterviewDetailResponse:
    session = service.get_interview(session_id)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Interview session '{session_id}' not found.",
        )
    enforce_session_ownership(actor, session)

    questions_response = [
        InterviewQuestionResponse(
            id=q.id,
            session_id=q.session_id,
            question_index=q.question_index,
            question_text=q.question_text,
            skill=q.skill,
            difficulty=q.difficulty,
            question_type=q.question_type,
            expected_answer_elements=q.expected_answer_elements,
            evaluation_criteria=q.evaluation_criteria,
            question_status=q.question_status,
        )
        for q in (session.questions or [])
    ]

    return InterviewDetailResponse(
        session_id=session.id,
        candidate_name=session.candidate_name,
        job_role=session.job_role,
        experience_level=session.experience_level,
        interview_type=session.interview_type,
        language=session.language,
        number_of_questions=session.number_of_questions,
        interview_duration=session.interview_duration,
        current_question_index=session.current_question_index,
        interview_status=session.interview_status,
        interview_plan=session.interview_plan,
        questions=questions_response,
        candidate_email=session.candidate_email,
        erpnext_job_opening=session.erpnext_job_opening,
        erpnext_job_applicant=session.erpnext_job_applicant,
        erpnext_assessment_id=session.erpnext_assessment_id,
        erpnext_interview_id=session.erpnext_interview_id,
        erpnext_interview_round=session.erpnext_interview_round,
        erpnext_sync_status=session.erpnext_sync_status,
        created_at=session.created_at,
        updated_at=session.updated_at,
        completed_at=session.completed_at,
    )


@router.post(
    "/{session_id}/start",
    status_code=status.HTTP_200_OK,
    summary="Start or resume an interview",
    description="Start or resume an interview session. Returns the current question to be answered.",
)
def start_interview(
    session_id: str,
    service: SessionService = Depends(get_session_service),
    actor: ActorContext = Depends(require_permission("interview:message")),
) -> dict:
    _get_authorized_session(session_id, service, actor)
    try:
        return service.start_session(session_id)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))
    except Exception as err:
        logger.error(f"Error starting interview {session_id}: {err}", exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(err))


@router.post(
    "/{session_id}/messages",
    response_model=CandidateMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Send candidate message to interview engine",
    description="Process candidate utterance, run intent classification, parallel evaluations, and return interviewer response.",
)
def send_candidate_message(
    session_id: str,
    payload: CandidateMessageRequest,
    service: SessionService = Depends(get_session_service),
    actor: ActorContext = Depends(require_permission("interview:message")),
) -> CandidateMessageResponse:
    _get_authorized_session(session_id, service, actor)
    try:
        return service.process_message(session_id, payload.message)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))
    except Exception as err:
        logger.error(f"Error processing message for {session_id}: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process message: {str(err)}",
        )


@router.get(
    "/{session_id}/history",
    response_model=InterviewHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get interview conversation history",
    description="Retrieve all interview questions, candidate responses, scores, and statistics.",
)
def get_interview_history(
    session_id: str,
    service: SessionService = Depends(get_session_service),
    actor: ActorContext = Depends(get_current_actor),
) -> InterviewHistoryResponse:
    _get_authorized_session(session_id, service, actor)
    try:
        return service.get_history(session_id)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.get(
    "/{session_id}/report",
    response_model=EvaluationReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Get final evaluation report",
    description="Retrieve the comprehensive final evaluation report for an interview session.",
)
def get_interview_report(
    session_id: str,
    service: SessionService = Depends(get_session_service),
    actor: ActorContext = Depends(get_current_actor),
) -> EvaluationReportResponse:
    session = _get_authorized_session(session_id, service, actor)

    report = session.report
    if not report:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Final report has not yet been generated for this session. Complete or end the interview first.",
        )

    return to_evaluation_report_response(report)


@router.post(
    "/{session_id}/end",
    response_model=EvaluationReportResponse,
    status_code=status.HTTP_200_OK,
    summary="End interview early and generate report",
    description="Terminate the interview session early, persist completed answers, and generate final evaluation report.",
)
def end_interview(
    session_id: str,
    service: SessionService = Depends(get_session_service),
    actor: ActorContext = Depends(require_permission("interview:message")),
) -> EvaluationReportResponse:
    _get_authorized_session(session_id, service, actor)
    try:
        report = service.end_session(session_id)
        return EvaluationReportResponse(
            id=report.id,
            session_id=report.session_id,
            overall_score=report.overall_score,
            technical_score=report.technical_score,
            communication_score=report.communication_score,
            strengths=report.strengths or [],
            weaknesses=report.weaknesses or [],
            recommendations=report.recommendations or [],
            learning_plan=report.learning_plan,
            full_report=report.full_report,
            created_at=report.created_at,
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))
    except Exception as err:
        logger.error(f"Error ending interview {session_id}: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to end interview: {str(err)}",
        )
