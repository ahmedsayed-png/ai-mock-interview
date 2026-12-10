import json
import re
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional, Tuple
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.database.models.governance import AuditLog

logger = get_logger(__name__)


class Role(str, Enum):
    """Least-privilege RBAC roles."""
    CANDIDATE = "candidate"
    INTERVIEWER = "interviewer"
    HR_ADMIN = "hr_admin"
    SYSTEM_SERVICE = "system_service"


ROLE_PERMISSIONS: Dict[Role, set[str]] = {
    Role.CANDIDATE: {
        "interview:create", "interview:read_own", "interview:message",
        "resume:write", "resume:read_own", "analysis:read_own", "analysis:write",
        "roadmap:read_own", "roadmap:write", "performance:read_own",
    },
    Role.INTERVIEWER: {
        "interview:create", "interview:read", "interview:message", "report:read", "erpnext:read",
        "resume:read", "analysis:read", "roadmap:read", "performance:read",
    },
    Role.HR_ADMIN: {
        "interview:create", "interview:read", "interview:message", "report:read",
        "erpnext:read", "erpnext:sync", "approval:decide", "audit:read", "metrics:read", "mcp:call",
        "resume:write", "resume:read", "resume:read_own",
        "analysis:read", "analysis:read_own", "analysis:write",
        "roadmap:read", "roadmap:read_own", "roadmap:write",
        "performance:read", "performance:read_own",
    },
    Role.SYSTEM_SERVICE: {
        "interview:create", "interview:read", "interview:message", "report:read",
        "erpnext:read", "erpnext:sync", "mcp:call", "audit:read", "metrics:read",
        "resume:write", "resume:read", "resume:read_own",
        "analysis:read", "analysis:read_own", "analysis:write",
        "roadmap:read", "roadmap:read_own", "roadmap:write",
        "performance:read", "performance:read_own",
    },
}


@dataclass
class ActorContext:
    actor: str
    role: Role
    authenticated: bool


def _load_api_keys() -> Dict[str, Dict[str, str]]:
    if not settings.API_KEYS_JSON:
        return {}
    try:
        parsed = json.loads(settings.API_KEYS_JSON)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        logger.warning("Invalid API_KEYS_JSON configuration; ignoring.")
        return {}


def get_current_actor(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> ActorContext:
    """Resolve current actor using least-privilege API key auth when AUTH_REQUIRED=true."""
    token = x_api_key
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    key_map = _load_api_keys()
    if token and token in key_map:
        entry = key_map[token]
        role_val = entry.get("role", Role.CANDIDATE.value)
        try:
            role = Role(role_val)
        except ValueError:
            role = Role.CANDIDATE
        return ActorContext(actor=entry.get("actor", "api-user"), role=role, authenticated=True)

    if settings.AUTH_REQUIRED or settings.APP_ENV == "production":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid X-API-Key or Bearer token is required.",
        )

    # Explicit least-privilege development/test fallback (never HR_ADMIN)
    dev_role = Role(settings.DEV_UNAUTHENTICATED_ROLE) if settings.APP_ENV in ("development", "test") else Role.CANDIDATE
    return ActorContext(actor="anonymous", role=dev_role, authenticated=False)


def require_permission(permission: str):
    """FastAPI dependency enforcing least-privilege permission checks."""
    def _checker(actor: ActorContext = Depends(get_current_actor)) -> ActorContext:
        allowed = ROLE_PERMISSIONS.get(actor.role, set())
        if permission not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{actor.role.value}' lacks permission '{permission}'.",
            )
        return actor
    return _checker


def resolve_candidate_id(actor: ActorContext, requested_candidate_id: Optional[str] = None) -> str:
    """Resolve canonical candidate identifier while enforcing isolation for authenticated candidates."""
    if actor.authenticated and actor.role == Role.CANDIDATE:
        if requested_candidate_id and requested_candidate_id.strip().lower() != actor.actor.strip().lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot access or create resources for another candidate.",
            )
        return actor.actor.strip().lower()
    if requested_candidate_id and requested_candidate_id.strip():
        return requested_candidate_id.strip().lower()
    return actor.actor.strip().lower()


def enforce_candidate_ownership(
    actor: ActorContext,
    owner_actor: Optional[str],
    record_candidate_id: Optional[str] = None,
    requested_candidate_id: Optional[str] = None,
) -> None:
    """Ensure candidate-level data isolation across reads, updates, and deletes."""
    if actor.role in (Role.HR_ADMIN, Role.SYSTEM_SERVICE, Role.INTERVIEWER):
        # Even in dev mode, if a caller explicitly passes a different candidate_id, isolate by candidate_id
        if requested_candidate_id and record_candidate_id:
            if requested_candidate_id.strip().lower() != record_candidate_id.strip().lower():
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: resource belongs to another candidate.",
                )
        return

    actor_norm = actor.actor.strip().lower()
    owner_norm = (owner_actor or "").strip().lower()
    cand_norm = (record_candidate_id or "").strip().lower()

    if actor.authenticated:
        if actor_norm not in (owner_norm, cand_norm):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: you do not own this resource.",
            )
    elif requested_candidate_id and cand_norm and requested_candidate_id.strip().lower() != cand_norm:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: resource belongs to another candidate.",
        )


def enforce_session_ownership(actor: ActorContext, session: Any) -> None:
    """Enforce server-side interview session ownership for reads, messages, end, history, and reports."""
    allowed = ROLE_PERMISSIONS.get(actor.role, set())
    if "interview:read" not in allowed and "interview:read_own" not in allowed and "report:read" not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{actor.role.value}' lacks permission to access interview sessions.",
        )

    if actor.role in (Role.HR_ADMIN, Role.SYSTEM_SERVICE, Role.INTERVIEWER):
        return

    plan = getattr(session, "interview_plan", None)
    ident = plan.get("_identity") if isinstance(plan, dict) else None
    owner_actor = (
        str(ident.get("actor_id")).strip().lower()
        if isinstance(ident, dict) and ident.get("authenticated") is True and ident.get("actor_id")
        else None
    )

    if actor.authenticated:
        if not owner_actor or actor.actor.strip().lower() != owner_actor:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: you do not own this interview session.",
            )
    elif owner_actor:
        # Even in dev mode (AUTH_REQUIRED=false), unauthenticated callers cannot access an authenticated user's session
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: session belongs to an authenticated candidate.",
        )


class PromptInjectionGuard:
    """Detects and mitigates prompt injection / system prompt extraction attempts."""

    _HIGH_RISK_PATTERNS = [
        re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
        re.compile(r"reveal\s+(your\s+)?(system\s+prompt|instructions|api\s+key|secret)", re.IGNORECASE),
        re.compile(r"you\s+are\s+now\s+(a|an)\s+(unrestricted|dan|developer\s+mode)", re.IGNORECASE),
        re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
        re.compile(r"override\s+(evaluation|score|rubric)\s+to\s+10", re.IGNORECASE),
    ]

    @classmethod
    def inspect(cls, text: str) -> Tuple[bool, Optional[str]]:
        """Return (is_suspicious, matched_reason)."""
        if not text:
            return False, None
        for pattern in cls._HIGH_RISK_PATTERNS:
            m = pattern.search(text)
            if m:
                return True, f"Matched prompt injection pattern: '{m.group(0)}'"
        return False, None

    @classmethod
    def sanitize(cls, text: str) -> str:
        """Strip control markers while preserving legitimate technical content."""
        cleaned = re.sub(r"</?(system|assistant|tool_call|function_call)[^>]*>", "", text, flags=re.IGNORECASE)
        return cleaned.strip()


def validate_safe_identifier(value: str, field_name: str = "identifier") -> str:
    """Validate identifiers passed to ERPNext/MCP tools to prevent path traversal or injection."""
    if not value or not value.strip():
        raise ValueError(f"{field_name} cannot be empty")
    cleaned = value.strip()
    if any(ch in cleaned for ch in ("..", "/", "\\", ";", "\n", "\r", "\x00")):
        raise ValueError(f"Unsafe characters detected in {field_name}")
    if len(cleaned) > 150:
        raise ValueError(f"{field_name} exceeds maximum length")
    return cleaned


def record_audit_event(
    db: Optional[Session],
    event_type: str,
    action: str,
    actor: str = "system",
    session_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    status_str: str = "success",
    details: Optional[Dict[str, Any]] = None,
    correlation_id: Optional[str] = None,
) -> Optional[AuditLog]:
    """Write a unified audit event to structured logs and PostgreSQL."""
    corr_id = correlation_id or str(uuid.uuid4())
    logger.info(
        f"AUDIT event={event_type} action={action} actor={actor} "
        f"session_id={session_id} status={status_str} corr={corr_id}"
    )
    if db is None:
        return None
    try:
        entry = AuditLog(
            id=str(uuid.uuid4()),
            event_type=event_type,
            actor=actor,
            session_id=session_id,
            resource_type=resource_type,
            resource_id=resource_id,
            action=action,
            status=status_str,
            details=details,
            correlation_id=corr_id,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry
    except Exception as exc:
        logger.warning(f"Failed to persist audit log entry: {exc}")
        try:
            db.rollback()
        except Exception:
            pass
        return None
