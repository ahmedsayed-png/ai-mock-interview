from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.schemas.roadmap import (
    LearningRoadmapResponse,
    RoadmapGenerateRequest,
    RoadmapHistoryResponse,
    RoadmapProgressResponse,
    RoadmapTaskResponse,
    RoadmapTaskUpdateRequest,
)
from app.core.security import ActorContext, require_permission
from app.database.connection import get_db
from app.services.roadmap_service import RoadmapService

router = APIRouter(prefix="/roadmap", tags=["Learning Roadmap"])


def get_roadmap_service(db: Session = Depends(get_db)) -> RoadmapService:
    return RoadmapService(db=db)


@router.post(
    "/generate",
    response_model=LearningRoadmapResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate or regenerate a Personalized Learning Roadmap",
)
def generate_roadmap(
    body: RoadmapGenerateRequest,
    actor: ActorContext = Depends(require_permission("roadmap:write")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> LearningRoadmapResponse:
    try:
        roadmap = service.generate_roadmap(
            actor=actor,
            candidate_id=body.candidate_id,
            skill_gap_analysis_id=body.skill_gap_analysis_id,
            resume_analysis_id=body.resume_analysis_id,
            session_id=body.session_id,
            job_role=body.job_role,
            regenerate=body.regenerate,
        )
        return LearningRoadmapResponse.model_validate(roadmap)
    except ValueError as err:
        detail = str(err)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=detail)


@router.get(
    "",
    response_model=LearningRoadmapResponse,
    summary="Retrieve active Learning Roadmap for the candidate",
)
def get_active_roadmap(
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("roadmap:read_own")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> LearningRoadmapResponse:
    roadmap = service.get_active_roadmap(actor=actor, candidate_id=candidate_id)
    if not roadmap:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active Learning Roadmap found. Generate one from your Skill Gap or Resume Analysis.",
        )
    return LearningRoadmapResponse.model_validate(roadmap)


@router.get(
    "/progress",
    response_model=RoadmapProgressResponse,
    summary="Retrieve overall roadmap and per-skill progress",
)
def get_roadmap_progress(
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("roadmap:read_own")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> RoadmapProgressResponse:
    try:
        prog = service.get_progress(actor=actor, candidate_id=candidate_id)
        return RoadmapProgressResponse(**prog)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))


@router.get(
    "/history",
    response_model=RoadmapHistoryResponse,
    summary="List historical Learning Roadmap versions",
)
def list_roadmap_history(
    candidate_id: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(require_permission("roadmap:read_own")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> RoadmapHistoryResponse:
    items, total = service.list_history(actor=actor, candidate_id=candidate_id, limit=limit, offset=offset)
    return RoadmapHistoryResponse(
        items=[LearningRoadmapResponse.model_validate(r) for r in items],
        total=total,
    )


@router.patch(
    "/tasks/{task_id}",
    response_model=RoadmapTaskResponse,
    summary="Start, update progress, or complete a roadmap task",
)
def update_roadmap_task(
    task_id: str,
    body: RoadmapTaskUpdateRequest,
    actor: ActorContext = Depends(require_permission("roadmap:write")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> RoadmapTaskResponse:
    try:
        task = service.update_task_status(
            task_id=task_id,
            status_val=body.status,
            actor=actor,
            progress_notes=body.progress_notes,
            candidate_id=body.candidate_id,
        )
        return RoadmapTaskResponse.model_validate(task)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err))
