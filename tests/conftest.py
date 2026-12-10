import os
import pytest
from typing import Generator
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Ensure test environment variables
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["GEMINI_API_KEY"] = "mock-api-key-for-testing"

from app.api.schemas.common import ExperienceLevel, InterviewType
from app.api.schemas.interview import (
    Competency,
    InterviewCreateRequest,
    InterviewPlan,
    PlannedQuestion,
)
from app.database.connection import Base, get_db
from app.main import create_application


@pytest.fixture(scope="session")
def test_engine():
    """Create SQLite in-memory engine shared across test session."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session(test_engine) -> Generator[Session, None, None]:
    """Provide a fresh transaction for each test."""
    connection = test_engine.connect()
    transaction = connection.begin()
    TestingSessionLocal = sessionmaker(bind=connection, autocommit=False, autoflush=False)
    session = TestingSessionLocal()

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def sample_create_request() -> InterviewCreateRequest:
    """Fixture providing a standard interview creation request."""
    return InterviewCreateRequest(
        candidate_name="Alice Candidate",
        job_role="Senior Python Engineer",
        erpnext_job_opening="HR-OPN-PY-001",
        experience_level=ExperienceLevel.SENIOR,
        interview_type=InterviewType.MIXED,
        language="English",
        number_of_questions=3,
        interview_duration=30,
    )


@pytest.fixture
def sample_interview_plan() -> InterviewPlan:
    """Fixture providing a valid structured interview plan."""
    return InterviewPlan(
        competencies=[
            Competency(
                name="Python Mastery & Concurrency",
                description="Understanding of GIL, asyncio, threading, and data structures.",
                target_skills=["Python", "AsyncIO", "Concurrency"],
            ),
            Competency(
                name="System Architecture & Scalability",
                description="Ability to architect scalable backend microservices.",
                target_skills=["Distributed Systems", "Caching", "PostgreSQL"],
            ),
        ],
        target_skills=["Python", "AsyncIO", "System Design"],
        questions=[
            PlannedQuestion(
                question_id="q-001",
                question_index=0,
                question_text="How does the Python Global Interpreter Lock (GIL) impact multi-threaded CPU-bound programs vs I/O-bound programs?",
                skill="Python",
                difficulty="medium",
                question_type="technical",
                expected_answer_elements=[
                    "GIL ensures single-threaded bytecode execution",
                    "Thread switching occurs during I/O operations",
                    "CPU-bound tasks do not achieve true parallelism using threading",
                    "Multiprocessing or native extensions bypass the GIL",
                ],
                evaluation_criteria=[
                    "Clear distinction between CPU-bound and I/O-bound threading behavior",
                    "Accurate explanation of GIL mechanics",
                ],
            ),
            PlannedQuestion(
                question_id="q-002",
                question_index=1,
                question_text="Describe how you would design an asynchronous task processing pipeline handling 10,000 tasks/second in Python.",
                skill="System Design",
                difficulty="hard",
                question_type="technical",
                expected_answer_elements=[
                    "Message broker (e.g. RabbitMQ, Kafka, Redis Streams)",
                    "Worker pooling with Celery / ARQ",
                    "Idempotency and retry strategies with dead-letter queues",
                    "Backpressure management",
                ],
                evaluation_criteria=[
                    "Architectural clarity and scalability considerations",
                    "Handling of failures, backpressure, and idempotency",
                ],
            ),
            PlannedQuestion(
                question_id="q-003",
                question_index=2,
                question_text="Tell me about a time you had a technical disagreement with a colleague regarding an architectural decision. How did you resolve it?",
                skill="Communication & Conflict Resolution",
                difficulty="medium",
                question_type="behavioral",
                expected_answer_elements=[
                    "Context and rationale for the disagreement",
                    "Data-driven or prototype-based evaluation",
                    "Collaborative discussion focusing on team/business goals",
                    "Positive outcome and retrospection",
                ],
                evaluation_criteria=[
                    "Use of STAR framework",
                    "Constructive attitude and empathy towards different perspectives",
                ],
            ),
        ],
        estimated_duration_minutes=30,
        summary="A thorough 3-question senior Python engineering interview covering language internals, distributed systems, and team collaboration.",
    )


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """TestClient fixture overriding get_db dependency."""
    app = create_application()

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
