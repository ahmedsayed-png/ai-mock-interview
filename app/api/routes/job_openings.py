"""Endpoints for listing and inspecting active ERPNext Job Openings with rich skill profiles."""

import threading
import time
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
import httpx

from app.core.logging import get_logger
from app.core.security import ActorContext, require_permission
from app.integrations.erpnext.client import ERPNextClient
from app.services.job_profile_service import RichJobProfile, build_rich_job_profile

logger = get_logger(__name__)

router = APIRouter(prefix="/job-openings", tags=["Job Openings"])

_CACHE_TTL_SECONDS = 30.0
_cache_lock = threading.Lock()
_openings_cache: Dict[str, Any] = {"ts": 0.0, "profiles": []}


def clear_job_openings_cache() -> None:
    """Clear the short-TTL job openings cache (used in tests or after seeding)."""
    with _cache_lock:
        _openings_cache["ts"] = 0.0
        _openings_cache["profiles"] = []


def _fetch_open_profiles(client: ERPNextClient) -> List[RichJobProfile]:
    if not client.is_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ERPNext integration is not configured; cannot retrieve active Job Openings.",
        )

    now = time.monotonic()
    with _cache_lock:
        if _openings_cache["profiles"] and (now - _openings_cache["ts"]) < _CACHE_TTL_SECONDS:
            return list(_openings_cache["profiles"])

    try:
        openings = client.list_job_openings(status="Open", limit=500)
    except Exception as exc:
        logger.warning(f"Failed to fetch open Job Openings from ERPNext: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ERPNext is currently unavailable; cannot retrieve active Job Openings.",
        ) from exc

    profiles: List[RichJobProfile] = []
    for op in openings:
        profiles.append(build_rich_job_profile(op))

    with _cache_lock:
        _openings_cache["ts"] = now
        _openings_cache["profiles"] = profiles

    return profiles


@router.get(
    "",
    summary="List active ERPNext Job Openings with rich skill profiles",
)
def list_active_job_openings(
    q: Optional[str] = Query(default=None, description="Search by job title, designation, or skill"),
    category: Optional[str] = Query(default=None, description="Filter by category/department"),
    designation: Optional[str] = Query(default=None, description="Filter by exact or partial designation"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: ActorContext = Depends(require_permission("interview:create")),
) -> Dict[str, Any]:
    client = ERPNextClient()
    profiles = _fetch_open_profiles(client)

    if q and q.strip():
        needle = q.strip().lower()
        profiles = [
            p
            for p in profiles
            if needle in p.job_title.lower()
            or needle in p.designation.lower()
            or needle in p.job_opening_id.lower()
            or needle in p.category.lower()
            or any(needle in s.lower() for s in p.technical_skills)
        ]

    if category and category.strip():
        cat_l = category.strip().lower()
        profiles = [p for p in profiles if cat_l in p.category.lower()]

    if designation and designation.strip():
        des_l = designation.strip().lower()
        profiles = [p for p in profiles if des_l in p.designation.lower()]

    total = len(profiles)
    sliced = profiles[offset : offset + limit]
    return {
        "items": [p.model_dump() for p in sliced],
        "total": total,
        "limit": limit,
        "offset": offset,
        "erpnext_available": True,
    }


@router.get(
    "/{job_opening_id}",
    summary="Get full ERPNext Job Opening profile",
)
def get_active_job_opening(
    job_opening_id: str,
    actor: ActorContext = Depends(require_permission("interview:create")),
) -> Dict[str, Any]:
    client = ERPNextClient()
    if not client.is_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ERPNext integration is not configured.",
        )

    try:
        opening = client.get_job_opening(job_opening_id)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"ERPNext Job Opening '{job_opening_id}' not found.",
            )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"ERPNext error retrieving '{job_opening_id}'.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ERPNext is currently unavailable.",
        ) from exc

    if not opening or opening.get("status") != "Open":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Job Opening '{job_opening_id}' is not active/open.",
        )

    desig = opening.get("designation") or opening.get("job_title") or ""
    try:
        desig_skills = client.get_designation_skills(desig) if desig else []
    except Exception:
        desig_skills = []

    profile = build_rich_job_profile(opening, designation_skills=desig_skills)
    return profile.model_dump()
