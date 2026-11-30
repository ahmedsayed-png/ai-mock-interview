from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.interviews import router as interviews_router
from app.api.routes.reports import router as reports_router
from app.api.schemas.health import HealthResponse
from app.core.config import settings
from app.core.logging import get_logger, setup_logging
from app.database.connection import check_db_connection
from app.graph.checkpointer import close_checkpointer

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager: initialize logging, verify DB connectivity."""
    setup_logging()
    logger.info(
        f"Starting AI Mock Interview Simulator API [env={settings.APP_ENV}, "
        f"model={settings.GEMINI_MODEL}]"
    )

    # Check database connectivity gracefully at startup
    db_connected = check_db_connection()
    if db_connected:
        logger.info("Database connection verified successfully.")
    else:
        logger.warning("Database connection could not be established at startup.")

    yield

    logger.info("Shutting down AI Mock Interview Simulator API.")
    close_checkpointer()


def create_application() -> FastAPI:
    """FastAPI application factory."""
    app = FastAPI(
        title="AI Mock Interview Simulator",
        description="Modular AI Mock Interview Simulator engine built with FastAPI, LangGraph, and Gemini.",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # Allow CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Global unhandled exception handler
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error(f"Unhandled server error on {request.method} {request.url.path}: {exc}", exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal server error occurred."},
        )

    # Health Check endpoints
    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["System"],
        summary="Application health check",
    )
    @app.get(
        "/api/v1/health",
        response_model=HealthResponse,
        tags=["System"],
        summary="Application health check (v1)",
    )
    def health_check() -> HealthResponse:
        db_healthy = check_db_connection()
        return HealthResponse(
            status="healthy" if db_healthy else "degraded",
            environment=settings.APP_ENV,
            version="0.1.0",
            database="connected" if db_healthy else "unreachable",
            details={
                "model": settings.GEMINI_MODEL,
                "database_status": "connected" if db_healthy else "unreachable",
            },
        )

    # Include API routers
    app.include_router(interviews_router, prefix="/api/v1")
    app.include_router(reports_router, prefix="/api/v1")

    return app


app = create_application()
