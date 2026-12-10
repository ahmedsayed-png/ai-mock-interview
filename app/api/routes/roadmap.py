from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.schemas.roadmap import (
    LearningRoadmapResponse,
    RoadmapAnalyzeRequest,
    RoadmapConfigureRequest,
    RoadmapGenerateConfirmedRequest,
    RoadmapGenerateRequest,
    RoadmapHistoryResponse,
    RoadmapProgressResponse,
    RoadmapSelectTrackRequest,
    RoadmapTaskResponse,
    RoadmapTaskUpdateRequest,
    RoadmapWorkflowResponse,
)
from app.core.security import ActorContext, require_permission
from app.database.connection import get_db
from app.services.roadmap_service import RoadmapService, TrackSelectionRequiredError

router = APIRouter(prefix="/roadmap", tags=["Learning Roadmap"])


def get_roadmap_service(db: Session = Depends(get_db)) -> RoadmapService:
    return RoadmapService(db=db)


@router.post(
    "/analyze",
    response_model=RoadmapWorkflowResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Analyze Job Title and/or Resume and recommend career tracks (no auto-selection)",
)
def analyze_and_recommend_tracks(
    body: RoadmapAnalyzeRequest,
    actor: ActorContext = Depends(require_permission("roadmap:write")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> RoadmapWorkflowResponse:
    try:
        wf = service.analyze_and_recommend_tracks(
            actor=actor,
            candidate_id=body.candidate_id,
            job_title=body.job_title,
            resume_id=body.resume_id,
            resume_analysis_id=body.resume_analysis_id,
            skill_gap_analysis_id=body.skill_gap_analysis_id,
        )
        return RoadmapWorkflowResponse.model_validate(wf)
    except ValueError as err:
        detail = str(err)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=detail)


@router.get(
    "/workflow/active",
    response_model=RoadmapWorkflowResponse,
    summary="Retrieve active Career Track selection & configuration workflow",
)
def get_active_workflow(
    candidate_id: Optional[str] = Query(default=None),
    actor: ActorContext = Depends(require_permission("roadmap:read_own")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> RoadmapWorkflowResponse:
    wf = service.get_active_workflow(actor=actor, candidate_id=candidate_id)
    if not wf:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active roadmap workflow found.",
        )
    return RoadmapWorkflowResponse.model_validate(wf)


@router.post(
    "/workflow/{workflow_id}/select-track",
    response_model=RoadmapWorkflowResponse,
    summary="Explicitly select and confirm a Career Track",
)
def select_career_track(
    workflow_id: str,
    body: RoadmapSelectTrackRequest,
    actor: ActorContext = Depends(require_permission("roadmap:write")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> RoadmapWorkflowResponse:
    try:
        wf = service.select_track(
            actor=actor,
            workflow_id=workflow_id,
            track_name=body.track_name,
            custom_track_description=body.custom_track_description,
            candidate_id=body.candidate_id,
        )
        return RoadmapWorkflowResponse.model_validate(wf)
    except ValueError as err:
        detail = str(err)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=detail)


@router.post(
    "/workflow/{workflow_id}/configure",
    response_model=RoadmapWorkflowResponse,
    summary="Configure learning preferences for the selected Career Track",
)
def configure_roadmap_workflow(
    workflow_id: str,
    body: RoadmapConfigureRequest,
    actor: ActorContext = Depends(require_permission("roadmap:write")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> RoadmapWorkflowResponse:
    try:
        cfg = body.model_dump(exclude={"candidate_id"})
        wf = service.configure_workflow(
            actor=actor,
            workflow_id=workflow_id,
            config_data=cfg,
            candidate_id=body.candidate_id,
        )
        return RoadmapWorkflowResponse.model_validate(wf)
    except TrackSelectionRequiredError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))
    except ValueError as err:
        detail = str(err)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=detail)


@router.post(
    "/workflow/{workflow_id}/generate",
    response_model=LearningRoadmapResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate personalized roadmap after explicit track confirmation",
)
def generate_confirmed_roadmap_endpoint(
    workflow_id: str,
    body: RoadmapGenerateConfirmedRequest,
    actor: ActorContext = Depends(require_permission("roadmap:write")),
    service: RoadmapService = Depends(get_roadmap_service),
) -> LearningRoadmapResponse:
    try:
        roadmap, irrelevant_completed = service.generate_confirmed_roadmap(
            actor=actor,
            workflow_id=workflow_id,
            regenerate=body.regenerate,
            candidate_id=body.candidate_id,
        )
        resp = LearningRoadmapResponse.model_validate(roadmap)
        resp.irrelevant_completed_tasks = irrelevant_completed
        return resp
    except TrackSelectionRequiredError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))
    except ValueError as err:
        detail = str(err)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=detail)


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
            workflow_session_id=body.workflow_session_id,
            confirmed_track_selection=body.confirmed_track_selection,
            roadmap_config=body.roadmap_config.model_dump() if body.roadmap_config else None,
        )
        return LearningRoadmapResponse.model_validate(roadmap)
    except TrackSelectionRequiredError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))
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
