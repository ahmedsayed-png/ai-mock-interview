"""Service for resolving rich, structured skill profiles from ERPNext Job Openings and catalog metadata."""

import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.services.tech_job_catalog import TECH_JOB_CATALOG

_CATALOG_BY_SEED_ID: Dict[str, Dict[str, Any]] = {r["seed_id"]: r for r in TECH_JOB_CATALOG}
_CATALOG_BY_TITLE: Dict[str, Dict[str, Any]] = {
    r["job_title"].strip().lower(): r for r in TECH_JOB_CATALOG
}


class RichJobProfile(BaseModel):
    """Complete job opening profile combining ERPNext source-of-truth with structured skills."""
    job_opening_id: str
    job_title: str
    designation: str
    category: str = "Technology"
    company: Optional[str] = None
    department: Optional[str] = None
    employment_type: Optional[str] = None
    experience_level: str = "mid"
    location: Optional[str] = None
    status: str = "Open"
    role_overview: str = ""
    technical_skills: List[str] = Field(default_factory=list)
    soft_skills: List[str] = Field(default_factory=list)
    tools: List[str] = Field(default_factory=list)
    responsibilities: List[str] = Field(default_factory=list)
    competencies: List[str] = Field(default_factory=list)
    preferred_skills: List[str] = Field(default_factory=list)
    qualifications: str = ""
    experience_requirements: str = ""
    description: str = ""

    @property
    def all_skills(self) -> List[str]:
        return list(dict.fromkeys(self.technical_skills + self.tools))


def strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", raw or "")).strip()


def extract_seed_id(description: str) -> Optional[str]:
    m = re.search(r"\[SEED-ID:\s*(TECH-\d+)\]", description or "")
    return m.group(1) if m else None


def format_job_description_html(role: Dict[str, Any]) -> str:
    """Render a structured HTML job description storing the full profile in ERPNext."""
    tech_li = "".join(f"<li>{s}</li>" for s in role["technical_skills"])
    soft_li = "".join(f"<li>{s}</li>" for s in role["soft_skills"])
    tools_li = "".join(f"<li>{s}</li>" for s in role["tools"])
    resp_li = "".join(f"<li>{s}</li>" for s in role["responsibilities"])
    comp_li = "".join(f"<li>{s}</li>" for s in role["competencies"])
    pref_str = ", ".join(role["preferred_skills"])
    return (
        f"<p><strong>Role Overview:</strong> {role['role_overview']}</p>"
        f"<p><strong>Category:</strong> {role['category']} | "
        f"<strong>Experience Level:</strong> {role['experience_level']} | "
        f"<strong>Location:</strong> {role['location']}</p>"
        f"<p><strong>Experience Requirements:</strong> {role['experience_requirements']}</p>"
        f"<p><strong>Qualifications:</strong> {role['qualifications']}</p>"
        f"<h4>Responsibilities</h4><ul>{resp_li}</ul>"
        f"<h4>Required Technical Skills</h4><ul>{tech_li}</ul>"
        f"<h4>Required Competencies</h4><ul>{comp_li}</ul>"
        f"<h4>Soft Skills</h4><ul>{soft_li}</ul>"
        f"<h4>Tools &amp; Frameworks</h4><ul>{tools_li}</ul>"
        f"<p><strong>Preferred Skills:</strong> {pref_str}</p>"
        f"<p><code>[SEED-ID: {role['seed_id']}]</code></p>"
    )


def _extract_section_items(html: str, heading: str) -> List[str]:
    pattern = re.compile(
        rf"<h4>\s*{re.escape(heading)}\s*</h4>\s*<ul>(.*?)</ul>",
        re.IGNORECASE | re.DOTALL,
    )
    m = pattern.search(html or "")
    if not m:
        return []
    return [strip_html(li) for li in re.findall(r"<li>(.*?)</li>", m.group(1), re.DOTALL) if strip_html(li)]


def build_rich_job_profile(
    opening: Dict[str, Any],
    designation_skills: Optional[List[str]] = None,
) -> RichJobProfile:
    """Resolve a complete RichJobProfile from an ERPNext Job Opening + Designation skills."""
    raw_desc = opening.get("description") or ""
    seed_id = extract_seed_id(raw_desc)
    title = (opening.get("job_title") or opening.get("name") or "").strip()
    desig = (opening.get("designation") or title).strip()

    catalog_entry = (
        _CATALOG_BY_SEED_ID.get(seed_id or "")
        or _CATALOG_BY_TITLE.get(title.lower())
        or _CATALOG_BY_TITLE.get(desig.lower())
    )

    parsed_tech = _extract_section_items(raw_desc, "Required Technical Skills")
    parsed_soft = _extract_section_items(raw_desc, "Soft Skills")
    parsed_tools = _extract_section_items(raw_desc, "Tools &amp; Frameworks") or _extract_section_items(raw_desc, "Tools & Frameworks")
    parsed_resp = _extract_section_items(raw_desc, "Responsibilities")
    parsed_comp = _extract_section_items(raw_desc, "Required Competencies")

    tech_skills = list(
        dict.fromkeys(
            (designation_skills or [])
            + parsed_tech
            + (catalog_entry["technical_skills"] if catalog_entry else [])
        )
    )
    soft_skills = parsed_soft or (list(catalog_entry["soft_skills"]) if catalog_entry else [])
    tools = parsed_tools or (list(catalog_entry["tools"]) if catalog_entry else [])
    responsibilities = parsed_resp or (list(catalog_entry["responsibilities"]) if catalog_entry else [])
    competencies = parsed_comp or (list(catalog_entry["competencies"]) if catalog_entry else [])
    preferred = list(catalog_entry["preferred_skills"]) if catalog_entry else []

    clean_overview = (
        catalog_entry["role_overview"]
        if catalog_entry
        else strip_html(raw_desc)[:350]
    )

    return RichJobProfile(
        job_opening_id=opening.get("name", ""),
        job_title=title,
        designation=desig,
        category=(catalog_entry["category"] if catalog_entry else (opening.get("department") or "Technology")),
        company=opening.get("company"),
        department=opening.get("department") or (catalog_entry["department"] if catalog_entry else None),
        employment_type=opening.get("employment_type") or (catalog_entry["employment_type"] if catalog_entry else None),
        experience_level=(catalog_entry["experience_level"] if catalog_entry else "mid"),
        location=opening.get("location") or (catalog_entry["location"] if catalog_entry else None),
        status=opening.get("status", "Open"),
        role_overview=clean_overview,
        technical_skills=tech_skills,
        soft_skills=soft_skills,
        tools=tools,
        responsibilities=responsibilities,
        competencies=competencies,
        preferred_skills=preferred,
        qualifications=(catalog_entry["qualifications"] if catalog_entry else ""),
        experience_requirements=(catalog_entry["experience_requirements"] if catalog_entry else ""),
        description=strip_html(raw_desc)[:500],
    )
