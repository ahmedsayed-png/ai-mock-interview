from typing import Any, Optional
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Global checkpointer singleton
_CHECKPOINTER: Optional[BaseCheckpointSaver] = None


def get_checkpointer(database_url: Optional[str] = None) -> BaseCheckpointSaver:
    """Instantiate and return the appropriate LangGraph checkpointer.

    Uses PostgreSQL checkpointer (PostgresSaver) when configured with a postgres database.
    Falls back to InMemorySaver for testing or non-postgres databases.
    """
    global _CHECKPOINTER
    if _CHECKPOINTER is not None:
        return _CHECKPOINTER

    url = database_url or settings.DATABASE_URL

    if url.startswith("postgresql"):
        try:
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool

            # Ensure URI is clean without SQLAlchemy driver prefix if present
            clean_url = url.replace("postgresql+psycopg2://", "postgresql://")
            clean_url = clean_url.replace("postgresql+psycopg://", "postgresql://")

            logger.info("Initializing PostgresSaver checkpointer with connection pool...")
            pool = ConnectionPool(
                conninfo=clean_url,
                open=True,
                max_size=20,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            )
            checkpointer = PostgresSaver(pool)
            checkpointer.setup()
            _CHECKPOINTER = checkpointer
            logger.info("PostgresSaver checkpointer initialized and configured successfully.")
            return _CHECKPOINTER
        except Exception as exc:
            logger.warning(
                f"Could not initialize PostgresSaver ({exc}). "
                f"Falling back to MemorySaver for session checkpointing."
            )

    logger.info("Using MemorySaver checkpointer.")
    _CHECKPOINTER = MemorySaver()
    return _CHECKPOINTER


def reset_checkpointer_for_testing(new_checkpointer: Optional[BaseCheckpointSaver] = None) -> None:
    """Helper to reset or inject checkpointer for unit/integration tests."""
    global _CHECKPOINTER
    close_checkpointer()
    _CHECKPOINTER = new_checkpointer or MemorySaver()


def close_checkpointer() -> None:
    """Cleanly close connection pools or resources held by checkpointer."""
    global _CHECKPOINTER
    if _CHECKPOINTER is not None:
        try:
            if hasattr(_CHECKPOINTER, "conn") and hasattr(_CHECKPOINTER.conn, "close"):
                _CHECKPOINTER.conn.close()
        except Exception:
            pass
        _CHECKPOINTER = None
