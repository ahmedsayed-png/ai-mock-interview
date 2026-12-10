"""Admin endpoints for Multi-API-Key Router health, token budget monitoring, and configuration."""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.security import ActorContext, record_audit_event, require_permission
from app.database.connection import get_db
from app.services.llm_router import get_llm_router
from sqlalchemy.orm import Session

router = APIRouter(prefix="/admin/api-management", tags=["API Management"])


class KeyUpdateRequest(BaseModel):
    enabled: Optional[bool] = None
    token_budget: Optional[int] = Field(default=None, ge=0)


class RouterConfigUpdateRequest(BaseModel):
    warning_pct: Optional[float] = Field(default=None, ge=1.0, le=100.0)
    critical_pct: Optional[float] = Field(default=None, ge=1.0, le=100.0)
    stop_pct: Optional[float] = Field(default=None, ge=1.0, le=100.0)
    max_retries: Optional[int] = Field(default=None, ge=1, le=10)
    provider_priority: Optional[List[str]] = None
    model_fallback_order: Optional[List[str]] = None


@router.get(
    "/overview",
    summary="Retrieve provider overview, safe key health, usage analytics, and routing timeline",
)
def get_api_management_overview(
    actor: ActorContext = Depends(require_permission("metrics:read")),
) -> Dict[str, Any]:
    return get_llm_router().get_dashboard_snapshot()


@router.patch(
    "/keys/{key_id}",
    summary="Enable/disable a configured API key or set its local token budget",
)
def update_managed_key(
    key_id: str,
    body: KeyUpdateRequest,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("approval:decide")),
) -> Dict[str, Any]:
    router_svc = get_llm_router()
    try:
        ks = router_svc.update_key_settings(
            key_id,
            enabled=body.enabled,
            token_budget=body.token_budget,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    record_audit_event(
        db,
        event_type="api_management",
        action="update_key_settings",
        actor=actor.actor,
        resource_type="managed_key",
        resource_id=key_id,
        details={"enabled": ks.enabled, "token_budget": ks.configured_token_budget},
    )
    return ks.to_safe_dict()


@router.patch(
    "/config",
    summary="Update router thresholds, retry limits, provider priority, and model fallback order",
)
def update_router_configuration(
    body: RouterConfigUpdateRequest,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("approval:decide")),
) -> Dict[str, Any]:
    router_svc = get_llm_router()
    router_svc.update_router_config(
        warning_pct=body.warning_pct,
        critical_pct=body.critical_pct,
        stop_pct=body.stop_pct,
        max_retries=body.max_retries,
        provider_priority=body.provider_priority,
        model_fallback_order=body.model_fallback_order,
    )
    record_audit_event(
        db,
        event_type="api_management",
        action="update_router_config",
        actor=actor.actor,
        resource_type="llm_router",
        details=body.model_dump(exclude_none=True),
    )
    return router_svc.get_dashboard_snapshot()["config"]
