from typing import Literal
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings and environment configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: Literal["development", "staging", "production", "test"] = Field(
        default="development",
        description="Application running environment",
    )
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Global logging level",
    )

    # Database & Supabase
    DATABASE_PROVIDER: Literal["postgres", "supabase", "sqlite"] = Field(
        default="postgres",
        description="Database provider (postgres, supabase, sqlite)",
    )
    DATABASE_URL: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/ai_mock_interview",
        description="SQLAlchemy database connection URL",
    )
    SUPABASE_URL: str = Field(default="", description="Optional Supabase project URL")
    SUPABASE_ANON_KEY: str = Field(default="", description="Optional Supabase anon key")
    SUPABASE_SERVICE_ROLE_KEY: str = Field(default="", description="Optional Supabase service role key")

    # Google Gemini LLM
    GEMINI_API_KEY: str = Field(
        default="",
        description="Google Gemini API Key",
    )
    GEMINI_MODEL: str = Field(
        default="gemini-3.1-flash-lite",
        description="Google Gemini model identifier for planner and evaluators",
    )

    # Evaluation and Optimization Rules
    FOLLOW_UP_SCORE_THRESHOLD: float = Field(
        default=6.0,
        description="Average score below which a targeted follow-up question is considered",
    )
    MAX_FOLLOW_UPS_PER_QUESTION: int = Field(
        default=2,
        description="Maximum allowed follow-up questions for a single main question",
    )
    MAX_AGENT_ITERATIONS: int = Field(
        default=12,
        description="Maximum allowed agent iterations per turn before halting",
    )

    # ERPNext Recruitment Integration
    ERPNEXT_ENABLED: bool = Field(default=False, description="Enable live ERPNext integration")
    ERPNEXT_URL: str = Field(default="", description="Base URL for ERPNext instance (e.g. http://localhost:8080)")
    ERPNEXT_API_KEY: str = Field(default="", description="ERPNext API Key")
    ERPNEXT_API_SECRET: str = Field(default="", description="ERPNext API Secret")
    ERPNEXT_TIMEOUT_SECONDS: float = Field(default=10.0, description="HTTP timeout for ERPNext requests")
    REQUIRE_HUMAN_APPROVAL_FOR_ERPNEXT: bool = Field(
        default=True,
        description="Require human-in-the-loop approval before creating official ERPNext Interview records",
    )

    # MCP Server & Client
    MCP_ENABLED: bool = Field(default=True, description="Enable built-in MCP server and client")
    MCP_SERVER_URL: str = Field(default="", description="Optional external MCP server URL")

    # Reliability (Retry & Circuit Breaker)
    RETRY_MAX_ATTEMPTS: int = Field(default=3, description="Max retry attempts for external calls")
    RETRY_BASE_DELAY_SECONDS: float = Field(default=0.5, description="Base delay for exponential backoff")
    CIRCUIT_BREAKER_FAILURE_THRESHOLD: int = Field(default=5, description="Failures before opening circuit")
    CIRCUIT_BREAKER_RECOVERY_SECONDS: float = Field(default=30.0, description="Seconds before half-open probe")

    # Security & Authorization
    AUTH_REQUIRED: bool = Field(default=False, description="Enforce API key / role-based authorization")
    API_KEYS_JSON: str = Field(
        default="",
        description="Optional JSON mapping of api_key -> {actor, role} for least-privilege auth",
    )
    PROMPT_INJECTION_BLOCK: bool = Field(
        default=True,
        description="Block high-confidence prompt injection attempts",
    )

    # Resume Storage & Limits
    RESUME_UPLOAD_DIR: str = Field(
        default="./data/resumes",
        description="Local directory for private uploaded resume files",
    )
    MAX_RESUME_SIZE_BYTES: int = Field(
        default=5 * 1024 * 1024,
        description="Maximum allowed resume file upload size in bytes (default 5MB)",
    )

    # Observability (Langfuse / LangSmith / Cost)
    OBSERVABILITY_PROVIDER: Literal["none", "langfuse", "langsmith"] = Field(
        default="none",
        description="LLM observability provider",
    )
    LANGFUSE_PUBLIC_KEY: str = Field(default="", description="Langfuse public key")
    LANGFUSE_SECRET_KEY: str = Field(default="", description="Langfuse secret key")
    LANGFUSE_HOST: str = Field(default="https://cloud.langfuse.com", description="Langfuse host")
    LANGSMITH_API_KEY: str = Field(default="", description="LangSmith API key")
    LANGSMITH_PROJECT: str = Field(default="ai-mock-interview", description="LangSmith project name")

    # Server configuration
    HOST: str = Field(default="0.0.0.0", description="API host")
    PORT: int = Field(default=8000, description="API port")

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not v:
            raise ValueError("DATABASE_URL cannot be empty")
        return v


def get_settings() -> Settings:
    """Instantiate and return settings singleton/instance."""
    return Settings()


settings = get_settings()
