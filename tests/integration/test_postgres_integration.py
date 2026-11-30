import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.api.schemas.common import ExperienceLevel, InterviewType
from app.api.schemas.interview import InterviewCreateRequest, InterviewPlan
from app.database.connection import Base
from app.database.models.interview_session import InterviewSession
from app.database.repositories.interview_repository import InterviewRepository
from app.graph.builder import build_interview_graph
from app.graph.checkpointer import get_checkpointer, reset_checkpointer_for_testing
from app.graph.state import InterviewState

# Real PostgreSQL test URL pointing to running docker container on 5433
POSTGRES_TEST_URL = "postgresql://postgres:postgres@localhost:5433/ai_mock_interview"


def is_postgres_available() -> bool:
    """Check if PostgreSQL test container is reachable."""
    try:
        engine = create_engine(POSTGRES_TEST_URL, connect_args={"connect_timeout": 2})
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not is_postgres_available(),
    reason="PostgreSQL integration container is not running on port 5433",
)


@pytest.fixture
def pg_session():
    """Session fixture connected to real PostgreSQL database."""
    engine = create_engine(POSTGRES_TEST_URL)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = TestingSession()
    yield session
    session.close()


def test_postgres_repository_persistence(pg_session):
    """Verify repository persistence and retrieval on real PostgreSQL."""
    repo = InterviewRepository(pg_session)
    session = InterviewSession(
        candidate_name="Postgres Integration User",
        job_role="Data Infrastructure Engineer",
        experience_level="senior",
        interview_type="technical",
        language="English",
        number_of_questions=2,
        interview_status="planned",
    )
    created = repo.create_session(session)
    assert created.id is not None

    retrieved = repo.get_session_by_id(created.id)
    assert retrieved is not None
    assert retrieved.candidate_name == "Postgres Integration User"


def test_postgres_checkpointer_integration():
    """Verify LangGraph PostgresSaver persists state to real PostgreSQL checkpoint tables."""
    checkpointer = get_checkpointer(database_url=POSTGRES_TEST_URL)
    graph = build_interview_graph(checkpointer=checkpointer)

    thread_id = "test-pg-thread-xyz"
    config = {"configurable": {"thread_id": thread_id}}

    state: InterviewState = {
        "session_id": thread_id,
        "candidate_name": "Checkpoint Candidate",
        "job_role": "SRE",
        "number_of_questions": 1,
        "interview_plan": {
            "questions": [
                {"question_id": "q-101", "question_index": 0, "question_text": "Describe incident management"}
            ]
        },
    }

    # Step 1: Run initialization
    out_1 = graph.invoke(state, config=config)
    assert out_1["interview_status"] == "in_progress"

    # Step 2: Retrieve state from real PostgreSQL checkpoints
    recovered_state = graph.get_state(config)
    assert recovered_state is not None
    assert recovered_state.values.get("candidate_name") == "Checkpoint Candidate"
    assert recovered_state.values.get("current_question_index") == 0
