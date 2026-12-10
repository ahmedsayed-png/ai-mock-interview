"""Idempotent ERPNext seeder for 60+ technology Job Openings and rich Designation skill profiles."""

import json
from typing import Any, Dict, List, Optional
from urllib.parse import quote
import httpx
from pydantic import BaseModel, Field

from app.core.logging import get_logger
from app.core.resilience import CircuitBreaker
from app.integrations.erpnext.client import ERPNextClient
from app.services.job_profile_service import extract_seed_id, format_job_description_html
from app.services.tech_job_catalog import TECH_JOB_CATALOG

logger = get_logger(__name__)


class SeedReport(BaseModel):
    """Structured summary of an idempotent ERPNext seeding run."""
    catalog_size: int = 0
    existing_found: int = 0
    created: int = 0
    updated: int = 0
    skipped_unrelated: int = 0
    failed: int = 0
    failed_details: List[Dict[str, str]] = Field(default_factory=list)
    total_active_tech_openings: int = 0


class ERPNextSeedService:
    """Idempotently seeds Skills, Designations, and Job Openings via ERPNext REST API."""

    def __init__(self, client: Optional[ERPNextClient] = None):
        self.client = client or ERPNextClient(
            circuit_breaker=CircuitBreaker("erpnext_seed", failure_threshold=50, recovery_timeout=10.0)
        )

    def _get_default_company(self) -> str:
        companies = self.client._request(
            "GET", "/api/resource/Company", params={"limit_page_length": 5}
        ).get("data", [])
        if companies and companies[0].get("name"):
            return companies[0]["name"]
        return "AI Interview Corp"

    def _ensure_skill(self, skill_name: str) -> bool:
        encoded = quote(skill_name, safe="")
        try:
            self.client._request("GET", f"/api/resource/Skill/{encoded}")
            return True
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 403:
                return False
            if exc.response.status_code != 404:
                raise
        try:
            self.client._request(
                "POST",
                "/api/resource/Skill",
                json_body={"skill_name": skill_name},
            )
            return True
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (409, 417):
                return True
            if exc.response.status_code == 403:
                return False
            raise

    def _ensure_designation(self, designation_name: str, skills: List[str]) -> None:
        accessible_skills: List[str] = []
        skill_check_blocked = False
        for sk in skills:
            if not skill_check_blocked:
                try:
                    if self._ensure_skill(sk):
                        accessible_skills.append(sk)
                    else:
                        skill_check_blocked = True
                except Exception:
                    skill_check_blocked = True

        encoded = quote(designation_name, safe="")
        skill_rows = [{"skill": sk} for sk in accessible_skills]
        try:
            existing = self.client._request("GET", f"/api/resource/Designation/{encoded}").get("data", {})
            existing_skills = [s.get("skill") for s in existing.get("skills", []) if s.get("skill")]
            if skill_rows and existing_skills != accessible_skills:
                self.client._request(
                    "PUT",
                    f"/api/resource/Designation/{encoded}",
                    json_body={"skills": skill_rows},
                )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            body: Dict[str, Any] = {"designation_name": designation_name}
            if skill_rows:
                body["skills"] = skill_rows
            self.client._request("POST", "/api/resource/Designation", json_body=body)

    def seed_tech_jobs(self, catalog: Optional[List[Dict[str, Any]]] = None) -> SeedReport:
        """Idempotently seed all technology Job Openings and Designation skill profiles."""
        if not self.client.is_configured:
            raise RuntimeError("ERPNext client is not configured; cannot seed Job Openings.")

        roles = catalog if catalog is not None else TECH_JOB_CATALOG
        report = SeedReport(catalog_size=len(roles))
        company = self._get_default_company()

        # 1. Inspect existing Job Openings
        existing_openings = self.client._request(
            "GET",
            "/api/resource/Job Opening",
            params={
                "fields": json.dumps(["name", "job_title", "designation", "status", "description"]),
                "limit_page_length": 500,
            },
        ).get("data", [])

        by_seed_id: Dict[str, Dict[str, Any]] = {}
        by_title_lower: Dict[str, Dict[str, Any]] = {}
        catalog_titles = {r["job_title"].strip().lower() for r in roles}

        for op in existing_openings:
            sid = extract_seed_id(op.get("description") or "")
            if sid:
                by_seed_id[sid] = op
            title_l = (op.get("job_title") or "").strip().lower()
            if title_l:
                if title_l in catalog_titles or sid:
                    by_title_lower[title_l] = op
                else:
                    report.skipped_unrelated += 1

        # 2. Seed each catalog role idempotently
        for role in roles:
            seed_id = role["seed_id"]
            title = role["job_title"]
            desig = role["designation"]
            desc_html = format_job_description_html(role)

            try:
                self._ensure_designation(desig, role["technical_skills"])

                matched = by_seed_id.get(seed_id) or by_title_lower.get(title.lower())
                if matched:
                    report.existing_found += 1
                    # Update only if description/designation differs (preserving unrelated records)
                    if (matched.get("description") or "") != desc_html or matched.get("designation") != desig:
                        encoded_name = quote(matched["name"], safe="")
                        self.client._request(
                            "PUT",
                            f"/api/resource/Job Opening/{encoded_name}",
                            json_body={
                                "job_title": title,
                                "designation": desig,
                                "company": company,
                                "status": "Open",
                                "description": desc_html,
                            },
                        )
                        report.updated += 1
                else:
                    self.client._request(
                        "POST",
                        "/api/resource/Job Opening",
                        json_body={
                            "job_title": title,
                            "designation": desig,
                            "company": company,
                            "status": "Open",
                            "description": desc_html,
                        },
                    )
                    report.created += 1
            except Exception as exc:
                report.failed += 1
                report.failed_details.append({"seed_id": seed_id, "job_title": title, "error": str(exc)[:180]})
                logger.warning(f"Failed seeding '{seed_id}' ({title}): {exc}")

        final_openings = self.client.list_job_openings(status="Open", limit=500)
        report.total_active_tech_openings = sum(
            1
            for op in final_openings
            if extract_seed_id(op.get("description") or "")
            or (op.get("job_title") or "").strip().lower() in catalog_titles
        )
        return report
