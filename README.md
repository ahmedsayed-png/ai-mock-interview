# AI Mock Interview Simulator

A modular, enterprise-grade AI Mock Interview Simulator migrating from legacy n8n workflows into an asynchronous Python application powered by **LangGraph**, **LangChain**, **Google Gemini**, **FastAPI**, and **PostgreSQL**.

---

## 1. Project Overview

The **AI Mock Interview Simulator** provides automated, structured, and realistic interview simulations across technical, behavioral, and mixed engineering roles.

### Core System Capabilities
- **Role-Calibrated Planning**: Generates competencies, progressive question sequences, expected answer elements, and evaluation rubrics using Google Gemini with Pydantic structured output.
- **Intent Classification**: Categorizes candidate messages into `ANSWER`, `UNCLEAR`, `HINT`, `SKIP`, and `END` with deterministic fast-path recognition.
- **Concurrent Parallel Evaluation**: Runs Technical and Communication Evaluators simultaneously using LangGraph parallel node execution.
- **Evaluation Merging & Optimization**: Merges evaluation dimensions, computes normalized scores, and evaluates against configurable follow-up rules (thresholds and attempt caps).
- **Adaptive Follow-Up & Guidance**: Generates targeted follow-up probes for missing concepts, provides encouraging contextual hints without revealing solutions, and solicits clarifications.
- **Skip & Early Termination Handling**: Gracefully handles skipped questions and early ends, tracking status and recalculating ground-truth metrics.
- **Persistent State & Checkpointing**: Session-thread isolated checkpointing powered by `PostgresSaver` (with `MemorySaver` fallback) for conversational resumption across service restarts.
- **Comprehensive Final Reports**: Synthesizes verified performance statistics, skill-by-skill analysis, actionable feedback, and a personalized learning plan stored in PostgreSQL.

---

## 2. Complete Workflow & Graph Architecture

```mermaid
flowchart TD
    CandidateMessage["Candidate Message Input"] --> RouteEntry{"Entry Router"}
    RouteEntry -->|"Init / No Answer"| InitSession["initialize_session_node"]
    InitSession --> LoadPlan["load_interview_plan_node"]
    LoadPlan --> SelectFirst["select_first_question_node"]
    SelectFirst --> ReturnCandidate["Return Opening Question"]

    RouteEntry -->|"Has Answer / Message"| IntentNode["classify_intent_node"]
    IntentNode --> IntentBranch{"Route by Intent"}

    %% ANSWER Branch
    IntentBranch -->|"ANSWER"| DispatchAnswer["dispatch_answer_node"]
    DispatchAnswer --> ParallelTech["evaluate_technical_node (Parallel)"]
    DispatchAnswer --> ParallelComm["evaluate_communication_node (Parallel)"]
    ParallelTech --> MergeNode["merge_evaluations_node (Fan-in)"]
    ParallelComm --> MergeNode
    MergeNode --> OptimizerNode["score_optimizer_node"]
    OptimizerNode --> OptimizerDecision{"Optimizer Decision"}
    
    OptimizerDecision -->|"ASK_TARGETED_FOLLOW_UP"| FollowUpNode["generate_follow_up_node"]
    FollowUpNode --> ReturnCandidate
    
    OptimizerDecision -->|"PROCEED_NEXT_QUESTION"| ProceedNode["proceed_next_question_node"]
    ProceedNode --> CheckComplete{"Interview Complete?"}
    
    %% HINT Branch
    IntentBranch -->|"HINT"| HintNode["handle_hint_node"]
    HintNode --> ReturnCandidate

    %% UNCLEAR Branch
    IntentBranch -->|"UNCLEAR"| ClarifyNode["handle_clarification_node"]
    ClarifyNode --> ReturnCandidate

    %% SKIP Branch
    IntentBranch -->|"SKIP"| SkipNode["handle_skip_node"]
    SkipNode --> CheckComplete

    %% END Branch
    IntentBranch -->|"END"| EndNode["handle_end_node"]
    EndNode --> ReportNode["generate_final_report_node"]

    %% Completion
    CheckComplete -->|"No (More Questions)"| ReturnCandidate
    CheckComplete -->|"Yes (Last Question)"| ReportNode
    ReportNode --> CompleteState["End / Report Saved"]
```

---

## 3. Technology Stack

- **Python**: 3.11+
- **Agent Orchestration**: LangGraph, LangChain
- **Checkpointer**: `langgraph-checkpoint-postgres`, `psycopg-binary`
- **LLM Provider**: Google Gemini API (`gemini-2.5-flash` via `langchain-google-genai`)
- **API Framework**: FastAPI, Uvicorn
- **Database & ORM**: PostgreSQL 16, SQLAlchemy 2.0, Psycopg2
- **Database Migrations**: Alembic
- **Validation**: Pydantic v2, Pydantic Settings
- **Testing**: Pytest, Pytest-Asyncio, HTTPX
- **Containerization**: Docker, Docker Compose

---

## 4. Project Structure

```
ai-mock-interview/
├── alembic/                      # Alembic migration scripts
│   ├── env.py
│   └── versions/                 # Version migration files
├── app/
│   ├── main.py                   # FastAPI application factory and lifespan
│   ├── api/
│   │   ├── routes/               # API endpoint routers
│   │   │   ├── interviews.py     # All interview planning & execution routes
│   │   │   └── reports.py        # Report retrieval endpoints
│   │   └── schemas/              # Pydantic schemas
│   │       ├── common.py         # Enums (CandidateIntent, OptimizerDecision, etc.)
│   │       ├── evaluation.py     # Technical, Communication, Merged, and Report models
│   │       ├── health.py         # Health check response model
│   │       ├── interview.py      # Plan, Question, Session, and Message schemas
│   │       └── report.py         # Report API responses
│   ├── core/
│   │   ├── config.py             # Pydantic Settings configuration
│   │   └── logging.py            # Redacting logger and credential sanitizer
│   ├── database/
│   │   ├── connection.py         # SQLAlchemy 2.0 engine and session factory
│   │   ├── models/               # SQLAlchemy ORM models
│   │   │   ├── interview_session.py
│   │   │   ├── interview_question.py
│   │   │   ├── interview_answer.py
│   │   │   └── evaluation_report.py
│   │   └── repositories/         # Database persistence repositories
│   │       └── interview_repository.py
│   ├── services/                 # Business logic services
│   │   ├── interview_service.py
│   │   ├── session_service.py
│   │   └── report_service.py
│   ├── graph/                    # LangGraph interview engine
│   │   ├── state.py              # TypedDict InterviewState
│   │   ├── checkpointer.py       # PostgresSaver / MemorySaver checkpointer setup
│   │   ├── builder.py            # Unified StateGraph builder
│   │   ├── nodes/                # Graph execution nodes
│   │   │   ├── initialize.py     # Session initialization and plan loading
│   │   │   ├── evaluation.py     # Parallel evaluation and score optimization
│   │   │   └── execution.py      # Follow-up, hint, skip, progression, and report
│   │   └── routing/              # Conditional edge routers
│   ├── agents/                   # Agent implementations
│   │   ├── planner.py            # Gemini structured interview planner
│   │   ├── intent_classifier.py  # Intent classification agent
│   │   ├── orchestrator.py       # InterviewOrchestrator coordinating turns
│   │   ├── report_generator.py   # Final report generator agent
│   │   └── evaluators/           # Evaluator agents
│   │       ├── technical_evaluator.py
│   │       ├── communication_evaluator.py
│   │       ├── optimizer.py
│   │       └── follow_up_generator.py
│   ├── prompts/                  # Prompt engineering templates
│   │   ├── planner.py
│   │   ├── intent.py
│   │   ├── evaluators.py
│   │   ├── follow_up.py
│   │   └── report.py
│   ├── tools/                    # Safe LangChain tools
│   │   └── interview_tools.py
│   └── utils/                    # Common formatting and helpers
├── tests/
│   ├── conftest.py               # Shared test fixtures & in-memory SQLite DB
│   ├── unit/                     # Unit tests
│   │   ├── test_config.py
│   │   ├── test_schemas.py
│   │   ├── test_models.py
│   │   ├── test_planner.py
│   │   ├── test_intent_classifier.py
│   │   ├── test_evaluators.py
│   │   ├── test_optimizer.py
│   │   ├── test_follow_up_generator.py
│   │   ├── test_report_generator.py
│   │   ├── test_execution_graph.py
│   │   ├── test_checkpointing.py
│   │   ├── test_tools.py
│   │   ├── test_graph.py
│   │   └── test_services.py
│   └── integration/              # Integration tests
│       ├── test_health.py
│       ├── test_api.py
│       └── test_engine_api.py
├── docs/                         # Architecture documentation & graph visualizations
│   └── workflow/                 # Rendered PNG and Mermaid diagrams
├── frontend/                     # React + TypeScript + Vite + Tailwind CSS Web GUI
│   ├── src/
│   │   ├── components/           # UI, Interview, and Workspace components
│   │   ├── pages/                # Dashboard, Create, Lobby, Workspace, Report, History
│   │   ├── services/             # Type-safe API client
│   │   ├── types/                # TypeScript interface definitions
│   │   └── layouts/              # Navigation and application shell
│   ├── Dockerfile                # Multi-stage production Nginx container
│   └── nginx.conf                # Client-side routing configuration
├── Dockerfile                    # API container definition
├── docker-compose.yml            # Multi-container orchestration (DB, API, Frontend)
├── alembic.ini                   # Alembic configuration
├── requirements.txt              # Pinned Python dependencies
├── pytest.ini                    # Test runner configuration
├── .env.example                  # Environment configuration template
└── README.md
```

---

## 5. Configuration

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

| Variable | Description | Default |
|---|---|---|
| `APP_ENV` | Application environment (`development`, `staging`, `production`, `test`) | `development` |
| `LOG_LEVEL` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) | `INFO` |
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://postgres:postgres@localhost:5432/ai_mock_interview` |
| `GEMINI_API_KEY` | Google Gemini API Key | *(Required for live planning and evaluations)* |
| `GEMINI_MODEL` | Google Gemini model identifier | `gemini-2.5-flash` |
| `FOLLOW_UP_SCORE_THRESHOLD` | Average score below which follow-up is triggered | `6.0` |
| `MAX_FOLLOW_UPS_PER_QUESTION`| Maximum follow-ups allowed per main question | `2` |
| `HOST` | API server host bind address | `0.0.0.0` |
| `PORT` | API server port | `8000` |

---

## 6. Installation & Execution

### 1. Set Up Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Apply Database Migrations

```bash
alembic upgrade head
```

### 3. Run Application Server

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Interactive interfaces & documentation:
- **Web Application GUI**: [http://localhost:3000](http://localhost:3000)
- **API Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **API ReDoc**: [http://localhost:8000/redoc](http://localhost:8000/redoc)

---

## 7. Docker Deployment

Deploy the entire full-stack platform (PostgreSQL, FastAPI Backend, and React Frontend):

```bash
docker compose up --build
```

- **Frontend Interface**: [http://localhost:3000](http://localhost:3000)
- **FastAPI API**: [http://localhost:8000](http://localhost:8000)
- **PostgreSQL**: `localhost:5433` (mapped from container `5432`)

---

## 8. API Endpoints & Usage

### 1. Create and Plan Interview
`POST /api/v1/interviews`
```json
{
  "candidate_name": "Jane Doe",
  "job_role": "Senior Python Backend Engineer",
  "experience_level": "senior",
  "interview_type": "mixed",
  "language": "English",
  "number_of_questions": 3,
  "interview_duration": 30
}
```

### 2. Start Interview Session
`POST /api/v1/interviews/{session_id}/start`
Returns opening question and starts the LangGraph conversational loop.

### 3. Send Candidate Message
`POST /api/v1/interviews/{session_id}/messages`
```json
{
  "message": "The GIL ensures only one native thread executes Python bytecodes at once, which limits CPU-bound scaling."
}
```
Response:
```json
{
  "response_message": "Thank you. Let's move to question 2 of 3:\n\nDescribe how you would design an asynchronous task processing pipeline...",
  "current_question_index": 1,
  "intent": "ANSWER",
  "interview_status": "in_progress",
  "is_completed": false,
  "evaluation_summary": {
    "technical_score": 8.5,
    "communication_score": 8.0,
    "average_score": 8.25
  }
}
```

### 4. Ask for a Hint
`POST /api/v1/interviews/{session_id}/messages`
```json
{
  "message": "Can I get a hint please?"
}
```
Returns a contextual hint while keeping the current question active.

### 5. Skip Current Question
`POST /api/v1/interviews/{session_id}/messages`
```json
{
  "message": "skip"
}
```
Marks question as skipped, records score `0.0`, and advances to the next question.

### 6. View Interview History
`GET /api/v1/interviews/{session_id}/history`
Retrieves full transcript of questions, answers, and scores.

### 7. View Final Report
`GET /api/v1/interviews/{session_id}/report`
Retrieves the comprehensive final evaluation report.

### 8. End Interview Early
`POST /api/v1/interviews/{session_id}/end`
Terminates the session and compiles the final report.

### 9. List Interviews
`GET /api/v1/interviews?limit=10&offset=0&status=in_progress`
Paginated search and status filtering.

---

## 9. Testing

Run all 54 tests:

```bash
pytest -v
```

All external Gemini calls are mocked in tests, enabling fast, offline, and reliable continuous integration.
