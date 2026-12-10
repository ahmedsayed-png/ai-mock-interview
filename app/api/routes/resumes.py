from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.agents.resume_analyzer import PromptInjectionError
from app.api.schemas.resume import (
    ResumeAnalysisListResponse,
    ResumeAnalyzeRequest,
    ResumeCompareRequest,
    ResumeCompareResponse,
    ResumeJobAnalysisResponse,
    ResumeListResponse,
    ResumeUploadResponse,
)
from app.core.logging import get_logger
from app.core.security import ActorContext, require_permission
from app.database.connection import get_db
from app.services.interview_service import ERPNextUnavailableError, InvalidJobOpeningError
from app.services.resume_parser import ResumeValidationError, ScannedPDFUnsupportedError
from app.services.resume_service import ResumeService

logger = get_logger(__name__)

router = APIRouter(prefix="/resumes", tags=["Resume Analysis"])


def get_resume_service(db: Session = Depends(get_db)) -> ResumeService:
    return ResumeService(db=db)


@router.post(
    "/upload",
    response_model=ResumeUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and parse a candidate resume (PDF, DOCX, TXT)",
)
async def upload_resume(
    file: UploadFile = File(...),
    candidate_id: Optional[str] = Form(default=None),
    candidate_name: Optional[str] = Form(default=None),
    actor: ActorContext = Depends(require_permission("resume:write")),
    service: ResumeService = Depends(get_resume_service),
) -> ResumeUploadResponse:
    content = await file.read()
    try:
        resume = service.upload_resume(
            filename=file.filename or "resume.txt",
            content=content,
            actor=actor,
            candidate_id=candidate_id,
            candidate_name=candidate_name,
        )
        return ResumeUploadResponse.model_validate(resume)
    except ScannedPDFUnsupportedError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))
    except ResumeValidationError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))
    except PromptInjectionError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))


@router.get(
    "",
    response_model=ResumeListResponse,
    summary="List uploaded resumes for the candidate",
)
def list_resumes(
    candidate_id: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(require_permission("resume:read_own")),
    service: ResumeService = Depends(get_resume_service),
) -> ResumeListResponse:
    items, total = service.list_resumes(actor=actor, candidate_id=candidate_id, limit=limit, offset=offset)
    return ResumeListResponse(
        items=[ResumeUploadResponse.model_validate(r) for r in items],
        total=total,
    )


@router.get(
    "/analyses/history",
    response_model=ResumeAnalysisListResponse,
    summary="Retrieve resume vs job description analysis history",
)
def list_analyses(
    candidate_id: Optional[str] = Query(default=None),
    resume_id: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(require_permission("analysis:read_own")),
    service: ResumeService = Depends(get_resume_service),
) -> ResumeAnalysisListResponse:
    items, total = service.list_analyses(
        actor=actor, candidate_id=candidate_id, resume_id=resume_id, limit=limit, offset=offset
    )
    return ResumeAnalysisListResponse(
        items=[ResumeJobAnalysisResponse.model_validate(a) for a in items],
        total=total,
    )


@router.get(
    "/analyses/{analysis_id}",
    response_model=ResumeJobAnalysisResponse,
    summary="Retrieve a specific resume vs job description analysis",
)
def get_analysis(
    analysis_id: str,
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("analysis:read_own")),
    service: ResumeService = Depends(get_resume_service),
) -> ResumeJobAnalysisResponse:
    try:
        analysis = service.get_analysis(analysis_id, actor=actor, candidate_id=candidate_id)
        return ResumeJobAnalysisResponse.model_validate(analysis)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.delete(
    "/analyses/{analysis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a resume job analysis",
)
def delete_analysis(
    analysis_id: str,
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("resume:write")),
    service: ResumeService = Depends(get_resume_service),
) -> None:
    try:
        service.delete_analysis(analysis_id, actor=actor, candidate_id=candidate_id)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.post(
    "/analyses/compare",
    response_model=ResumeCompareResponse,
    summary="Compare resume match results across multiple job descriptions",
)
def compare_analyses(
    body: ResumeCompareRequest,
    actor: ActorContext = Depends(require_permission("analysis:read_own")),
    service: ResumeService = Depends(get_resume_service),
) -> ResumeCompareResponse:
    try:
        res = service.compare_analyses(
            analysis_ids=body.analysis_ids,
            actor=actor,
            candidate_id=body.candidate_id,
        )
        return ResumeCompareResponse(**res)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.get(
    "/{resume_id}",
    response_model=ResumeUploadResponse,
    summary="Get resume metadata and parsed profile",
)
def get_resume(
    resume_id: str,
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("resume:read_own")),
    service: ResumeService = Depends(get_resume_service),
) -> ResumeUploadResponse:
    try:
        resume = service.get_resume(resume_id, actor=actor, candidate_id=candidate_id)
        return ResumeUploadResponse.model_validate(resume)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.delete(
    "/{resume_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an uploaded resume and its analyses",
)
def delete_resume(
    resume_id: str,
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("resume:write")),
    service: ResumeService = Depends(get_resume_service),
) -> None:
    try:
        service.delete_resume(resume_id, actor=actor, candidate_id=candidate_id)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.post(
    "/{resume_id}/analyze",
    response_model=ResumeJobAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Analyze resume against an ERPNext Job Opening or manual job description",
)
def analyze_resume(
    resume_id: str,
    body: ResumeAnalyzeRequest,
    actor: ActorContext = Depends(require_permission("analysis:write")),
    service: ResumeService = Depends(get_resume_service),
) -> ResumeJobAnalysisResponse:
    try:
        analysis = service.analyze_resume(resume_id=resume_id, req=body, actor=actor)
        return ResumeJobAnalysisResponse.model_validate(analysis)
    except InvalidJobOpeningError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))
    except ERPNextUnavailableError as err:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(err))
    except PromptInjectionError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))
    except ValueError as err:
        detail = str(err)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=detail)
