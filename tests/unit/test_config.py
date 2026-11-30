import pytest
from pydantic import ValidationError
from app.core.config import Settings


def test_settings_defaults():
    settings = Settings(
        DATABASE_URL="postgresql://user:pass@localhost:5432/testdb",
        GEMINI_API_KEY="test-key",
    )
    assert settings.APP_ENV == "development" or settings.APP_ENV == "test"
    assert settings.LOG_LEVEL == "INFO"
    assert settings.GEMINI_MODEL == "gemini-3.1-flash-lite"
    assert "postgresql://" in settings.DATABASE_URL


def test_settings_invalid_environment():
    with pytest.raises(ValidationError):
        Settings(APP_ENV="unsupported_environment")


def test_settings_empty_database_url():
    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="")
