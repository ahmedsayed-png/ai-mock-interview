import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.core.resilience import CircuitBreaker, RetryPolicy
from app.core.security import validate_safe_identifier

logger = get_logger(__name__)


class ERPNextError(RuntimeError):
    """Raised when an ERPNext API operation fails."""


def _strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", raw or "")).strip()


def _is_transient_erpnext_error(exc: BaseException) -> bool:
    """Retry only transient network/timeout/408/429/5xx errors; fail fast on permanent 4xx."""
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code in (408, 429) or code >= 500
    return isinstance(exc, (httpx.RequestError, ERPNextError))


class ERPNextClient:
    """Resilient REST client for ERPNext Recruitment doctypes."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        timeout: Optional[float] = None,
        http_client: Optional[httpx.Client] = None,
        circuit_breaker: Optional[CircuitBreaker] = None,
        retry_policy: Optional[RetryPolicy] = None,
    ):
        self.base_url = (base_url or settings.ERPNEXT_URL or "").rstrip("/")
        self.api_key = api_key if api_key is not None else settings.ERPNEXT_API_KEY
        self.api_secret = api_secret if api_secret is not None else settings.ERPNEXT_API_SECRET
        self.timeout = timeout or settings.ERPNEXT_TIMEOUT_SECONDS
        self._custom_http_client = http_client
        self.circuit_breaker = circuit_breaker or CircuitBreaker("erpnext")
        self.retry_policy = retry_policy or RetryPolicy(
            retryable_exceptions=(httpx.RequestError, httpx.HTTPStatusError, ERPNextError),
            should_retry=_is_transient_erpnext_error,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.api_secret)

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"token {self.api_key}:{self.api_secret}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not self.base_url:
            raise ERPNextError("ERPNEXT_URL is not configured.")

        url = f"{self.base_url}{path}"

        def _do_call() -> Dict[str, Any]:
            if self._custom_http_client is not None:
                resp = self._custom_http_client.request(
                    method, url, headers=self._headers(), params=params, json=json_body, timeout=self.timeout
                )
                resp.raise_for_status()
                return resp.json()
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.request(
                    method, url, headers=self._headers(), params=params, json=json_body
                )
                resp.raise_for_status()
                return resp.json()

        return self.circuit_breaker.call(self.retry_policy.execute, _do_call)

    # --- Job Openings & Designations ---

    def list_job_openings(self, status: str = "Open", limit: int = 100) -> List[Dict[str, Any]]:
        params = {
            "fields": json.dumps(
                ["name", "job_title", "department", "designation", "employment_type", "status", "description"]
            ),
            "filters": json.dumps([["status", "=", status]]),
            "limit_page_length": limit,
        }
        res = self._request("GET", "/api/resource/Job Opening", params=params)
        return res.get("data", [])

    def get_job_opening(self, job_opening_id: str) -> Dict[str, Any]:
        safe_id = validate_safe_identifier(job_opening_id, "job_opening_id")
        res = self._request("GET", f"/api/resource/Job Opening/{quote(safe_id, safe='')}")
        return res.get("data", {})

    def get_designation_skills(self, designation: str) -> List[str]:
        if not designation or not designation.strip():
            return []
        safe_desig = validate_safe_identifier(designation, "designation")
        res = self._request("GET", f"/api/resource/Designation/{quote(safe_desig, safe='')}")
        data = res.get("data", {})
        return [s.get("skill") for s in data.get("skills", []) if s.get("skill")]

    def match_job_opening(self, query_text: str) -> Dict[str, Any]:
        """Match a candidate query or job role against open ERPNext Job Openings."""
        openings = self.list_job_openings(status="Open")
        lower = (query_text or "").lower()

        # 1. Exact Job Opening ID match
        matches = [o for o in openings if o.get("name") and o["name"].lower() in lower]

        # 2. Substring match on job_title or designation
        if not matches:
            matches = [
                o for o in openings
                if (o.get("job_title") and o["job_title"].lower() in lower)
                or (o.get("designation") and o["designation"].lower() in lower)
            ]

        # 3. Token overlap match
        if not matches:
            stop = {
                "i", "am", "my", "name", "is", "want", "to", "be", "interviewed", "interview",
                "me", "for", "a", "an", "the", "with", "questions", "question", "start", "mock",
                "technical", "behavioral", "position", "role", "job", "applying", "candidate", "email", "and",
            }
            tokens = [t for t in re.split(r"\s+", re.sub(r"[^a-z0-9\s]", " ", lower)) if len(t) > 2 and t not in stop]
            if tokens:
                best_score = 0
                scored = []
                for o in openings:
                    hay = f"{o.get('job_title', '')} {o.get('designation', '')} {o.get('department', '')}".lower()
                    score = sum(1 for t in tokens if t in hay)
                    best_score = max(best_score, score)
                    scored.append((o, score))
                if best_score >= 2 or (len(tokens) == 1 and best_score == 1):
                    matches = [o for o, s in scored if s == best_score]

        if len(matches) == 1:
            matched = matches[0]
            skills: List[str] = []
            if matched.get("designation"):
                try:
                    skills = self.get_designation_skills(matched["designation"])
                except Exception as exc:
                    logger.warning(f"Failed to fetch designation skills for '{matched['designation']}': {exc}")
            return {
                "status": "matched",
                "opening": matched,
                "job_opening_id": matched.get("name"),
                "job_title": matched.get("job_title"),
                "designation": matched.get("designation"),
                "department": matched.get("department"),
                "description": _strip_html(matched.get("description", "")),
                "required_skills": skills,
            }
        if len(matches) > 1:
            return {"status": "multiple", "matches": matches}
        return {"status": "none", "available": openings}

    # --- Job Applicants ---

    def find_job_applicant(
        self,
        email_id: Optional[str] = None,
        applicant_name: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        if email_id:
            params = {
                "fields": json.dumps(["name", "applicant_name", "email_id", "job_title", "status"]),
                "filters": json.dumps([["email_id", "=", email_id.strip().lower()]]),
                "limit_page_length": 5,
            }
            data = self._request("GET", "/api/resource/Job Applicant", params=params).get("data", [])
            if data:
                return data[0]
        if applicant_name:
            params = {
                "fields": json.dumps(["name", "applicant_name", "email_id", "job_title", "status"]),
                "filters": json.dumps([["applicant_name", "like", f"%{applicant_name.strip()}%"]]),
                "limit_page_length": 5,
            }
            data = self._request("GET", "/api/resource/Job Applicant", params=params).get("data", [])
            if data:
                return data[0]
        return None

    def find_or_create_job_applicant(
        self,
        applicant_name: str,
        email_id: Optional[str] = None,
        job_opening: Optional[str] = None,
    ) -> Dict[str, Any]:
        existing = self.find_job_applicant(email_id=email_id, applicant_name=applicant_name if not email_id else None)
        if existing:
            return existing

        payload: Dict[str, Any] = {
            "applicant_name": applicant_name,
            "status": "Open",
        }
        if email_id:
            payload["email_id"] = email_id.strip().lower()
        if job_opening:
            payload["job_title"] = job_opening

        res = self._request("POST", "/api/resource/Job Applicant", json_body=payload)
        return res.get("data", {})

    # --- AI Mock Interview Assessments ---

    def find_existing_assessment(self, session_id: str) -> Optional[Dict[str, Any]]:
        safe_sid = validate_safe_identifier(session_id, "session_id")
        params = {
            "fields": json.dumps(["name", "job_applicant", "job_opening", "interview_session_id", "overall_score", "interview_status"]),
            "filters": json.dumps([["interview_session_id", "=", safe_sid]]),
            "limit_page_length": 1,
        }
        data = self._request("GET", "/api/resource/AI Mock Interview Assessment", params=params).get("data", [])
        return data[0] if data else None

    def create_or_update_assessment(self, session_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        existing = self.find_existing_assessment(session_id)
        if existing and existing.get("name"):
            docname = validate_safe_identifier(existing["name"], "assessment_docname")
            res = self._request(
                "PUT",
                f"/api/resource/AI Mock Interview Assessment/{quote(docname, safe='')}",
                json_body=payload,
            )
            return res.get("data", existing)
        res = self._request("POST", "/api/resource/AI Mock Interview Assessment", json_body=payload)
        return res.get("data", {})

    # --- Interview Rounds & Official ERPNext Interviews ---

    def list_interview_rounds(self, limit: int = 50) -> List[Dict[str, Any]]:
        params = {
            "fields": json.dumps(["name", "round_name", "designation"]),
            "limit_page_length": limit,
        }
        return self._request("GET", "/api/resource/Interview Round", params=params).get("data", [])

    def match_interview_round(self, job_role: str) -> Optional[Dict[str, Any]]:
        rounds = self.list_interview_rounds()
        role_lower = (job_role or "").lower()
        for r in rounds:
            desig = (r.get("designation") or "").lower()
            rname = (r.get("round_name") or "").lower()
            if (desig and (role_lower == desig or role_lower in desig or desig in role_lower)) or (
                rname and role_lower and rname in role_lower
            ):
                return r
        return None

    def find_existing_interview(self, job_applicant: str, interview_round: str) -> Optional[Dict[str, Any]]:
        params = {
            "fields": json.dumps(["name", "job_applicant", "interview_round", "status"]),
            "filters": json.dumps([
                ["job_applicant", "=", job_applicant],
                ["interview_round", "=", interview_round],
            ]),
            "limit_page_length": 1,
        }
        data = self._request("GET", "/api/resource/Interview", params=params).get("data", [])
        return data[0] if data else None

    def create_official_interview(
        self,
        job_applicant: str,
        interview_round: str,
        job_opening: Optional[str] = None,
        assessment_id: Optional[str] = None,
        overall_score: Optional[float] = None,
    ) -> Dict[str, Any]:
        existing = self.find_existing_interview(job_applicant, interview_round)
        if existing:
            return existing

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        payload: Dict[str, Any] = {
            "job_applicant": job_applicant,
            "interview_round": interview_round,
            "status": "Under Review",
            "scheduled_on": today,
            "from_time": "09:00:00",
            "to_time": "09:30:00",
            "interview_summary": (
                f"AI Mock Interview Assessment: {assessment_id or 'N/A'} | "
                f"Overall Score: {overall_score if overall_score is not None else 'N/A'}/10"
            ),
        }
        if job_opening:
            payload["job_opening"] = job_opening

        res = self._request("POST", "/api/resource/Interview", json_body=payload)
        return res.get("data", {})
