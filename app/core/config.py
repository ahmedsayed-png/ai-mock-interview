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

    # Database
    DATABASE_URL: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/ai_mock_interview",
        description="SQLAlchemy database connection URL",
    )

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
