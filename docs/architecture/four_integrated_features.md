# Integrated Candidate Improvement Features

This document describes the four integrated AI features added to the AI Mock Interview System, preserving the existing FastAPI + LangGraph + SQLAlchemy + Alembic + PostgreSQL + React/Vite architecture.

## 1. Feature Overview & Data Flow

1. **Resume vs Job Description Analysis** (`/resume-analysis`, `/api/v1/resumes/*`)
   - Candidates upload resumes (`.pdf`, `.docx`, `.txt`) validated by extension, magic bytes/archive structure, and size limit (`MAX_RESUME_SIZE_BYTES`).
   - Text extraction (`app/services/resume_parser.py`) is strictly separated from AI interpretation (`app/agents/resume_analyzer.py`). Scanned/image-only PDFs are rejected with an explicit `422` message.
   - Untrusted resume and JD text is inspected via `PromptInjectionGuard` and delimited before LLM calls.
   - Scores are calculated deterministically using a transparent weighted rubric (`required_skills` 45%, `experience` 25%, `preferred_skills` 15%, `relevant_projects` 10%, `education` 5%).
   - All results are advisory only and never make autonomous hiring decisions.

2. **Skill Gap Analysis** (`/skill-gaps`, `/api/v1/skill-gaps/*`)
   - Evaluates completed interview sessions (`InterviewQuestion`, `InterviewAnswer`, `EvaluationReport`), optional ERPNext Job Opening designation skills, and optional `ResumeJobAnalysis`.
   - Categorizes skills into `Technical Skills`, `Problem-Solving Skills`, `Communication Skills`, and `Role-Specific Skills`.
   - Distinguishes `directly_evaluated`, `inferred`, and `unevaluated` skills—never inventing proficiency scores for unevaluated skills.
   - Keeps interview evidence and resume evidence strictly separate (`evidence_source`: `interview` | `resume` | `both` | `none`).

3. **Personalized Learning Roadmap** (`/roadmap`, `/api/v1/roadmap/*`)
   - Prioritizes skills by job role importance, gap size, interview evidence, and learning dependencies.
   - Generates phased weekly plans and actionable tasks with verified official documentation URLs (never fabricating URLs; unverified resources omit `url`).
   - Preserves `completed` and `in_progress` tasks across roadmap regeneration using normalized `task_key` matching.

4. **Interview Performance Comparison** (`/performance`, `/api/v1/performance/*`)
   - Analyzes only `completed` interviews from the database (no synthetic historical data).
   - Tracks overall, technical, communication, and per-skill trends, improved/declined skills, and repeated weaknesses.
   - Supports multi-session side-by-side comparison with explicit comparability warnings when job roles or interview types differ.

## 2. Database Models & Migrations

Migration: `alembic/versions/b2c3d4e5f6a7_four_integrated_features.py` (revises `a1b2c3d4e5f6`).

New tables:
- `resumes`
- `resume_job_analyses`
- `skill_gap_analyses`
- `learning_roadmaps`
- `learning_roadmap_tasks`

Run migrations with:
```bash
alembic upgrade head
```

## 3. LangGraph Integration

- `app/graph/post_interview_graph.py` provides `build_post_interview_graph()`, chaining `skill_gap_analysis` -> `learning_roadmap` using LangGraph `StateGraph`.
- All AI agents use Pydantic structured outputs (`with_structured_output`), `track_agent_execution` for token/latency/cost observability, and deterministic fallbacks when `GEMINI_API_KEY` is unavailable.

## 4. Security & Privacy

- Resumes are stored in `RESUME_UPLOAD_DIR` (default `./data/resumes`) using UUID filenames and path-traversal checks; no public static URL is exposed.
- Candidate-level data isolation is enforced via `resolve_candidate_id` and `enforce_candidate_ownership` in `app/core/security.py`.
- Prompt injection detection (`PromptInjectionGuard`) blocks high-risk injection attempts in uploaded documents and job descriptions.

## 5. Testing

Run unit and non-Postgres integration tests:
```bash
pytest tests/unit tests/integration -k "not postgres"
```
Run frontend production build:
```bash
cd frontend && npm run build
```
