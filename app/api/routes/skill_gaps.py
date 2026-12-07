from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.schemas.skill_gap import (
    SkillGapAnalysisResponse,
    SkillGapGenerateRequest,
    SkillGapItem,
)
from app.core.security import ActorContext, require_permission
from app.database.connection import get_db
from app.services.skill_gap_service import SkillGapService

router = APIRouter(prefix="/skill-gaps", tags=["Skill Gap Analysis"])


def get_skill_gap_service(db: Session = Depends(get_db)) -> SkillGapService:
    return SkillGapService(db=db)


@router.post(
    "/generate",
    response_model=SkillGapAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate or retrieve Skill Gap Analysis for a completed interview session",
)
def generate_skill_gap(
    body: SkillGapGenerateRequest,
    actor: ActorContext = Depends(require_permission("analysis:write")),
    service: SkillGapService = Depends(get_skill_gap_service),
) -> SkillGapAnalysisResponse:
    try:
        record = service.generate_for_session(
            session_id=body.session_id,
            actor=actor,
            resume_analysis_id=body.resume_analysis_id,
            candidate_id=body.candidate_id,
            force_regenerate=body.force_regenerate,
        )
        return SkillGapAnalysisResponse.model_validate(record)
    except ValueError as err:
        detail = str(err)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=detail)


@router.get(
    "/session/{session_id}",
    response_model=SkillGapAnalysisResponse,
    summary="Retrieve Skill Gap Analysis for a session",
)
def get_skill_gap_by_session(
    session_id: str,
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("analysis:read_own")),
    service: SkillGapService = Depends(get_skill_gap_service),
) -> SkillGapAnalysisResponse:
    try:
        record = service.get_by_session(session_id, actor=actor, candidate_id=candidate_id)
        return SkillGapAnalysisResponse.model_validate(record)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.get(
    "/{analysis_id}",
    response_model=SkillGapAnalysisResponse,
    summary="Retrieve Skill Gap Analysis by ID",
)
def get_skill_gap(
    analysis_id: str,
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("analysis:read_own")),
    service: SkillGapService = Depends(get_skill_gap_service),
) -> SkillGapAnalysisResponse:
    try:
        record = service.get_by_id(analysis_id, actor=actor, candidate_id=candidate_id)
        return SkillGapAnalysisResponse.model_validate(record)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.get(
    "/{analysis_id}/skills/{skill_name}",
    response_model=SkillGapItem,
    summary="Retrieve detailed breakdown for a specific skill",
)
def get_skill_detail(
    analysis_id: str,
    skill_name: str,
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("analysis:read_own")),
    service: SkillGapService = Depends(get_skill_gap_service),
) -> SkillGapItem:
    try:
        item: Dict[str, Any] = service.get_skill_detail(
            analysis_id=analysis_id,
            skill_name=skill_name,
            actor=actor,
            candidate_id=candidate_id,
        )
        return SkillGapItem.model_validate(item)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))
