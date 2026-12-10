from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.erpnext import router as erpnext_router
from app.api.routes.governance import router as governance_router
from app.api.routes.interviews import router as interviews_router
from app.api.routes.job_openings import router as job_openings_router
from app.api.routes.agent_activity import router as agent_activity_router
from app.api.routes.api_management import router as api_management_router
from app.api.routes.performance import router as performance_router
from app.api.routes.reports import router as reports_router
from app.api.routes.resumes import router as resumes_router
from app.api.routes.roadmap import router as roadmap_router
from app.api.routes.skill_gaps import router as skill_gaps_router
from app.api.schemas.health import HealthResponse
from app.core.config import settings
from app.core.logging import get_logger, setup_logging
from app.core.observability import configure_observability
from app.database.connection import check_db_connection
from app.graph.checkpointer import close_checkpointer
from app.mcp.router import router as mcp_router

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager: initialize logging, verify DB connectivity."""
    setup_logging()
    configure_observability()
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

    # Restrict CORS to configured trusted origins (never combine wildcard '*' with credentials)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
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
    app.include_router(job_openings_router, prefix="/api/v1")
    app.include_router(agent_activity_router, prefix="/api/v1")
    app.include_router(api_management_router, prefix="/api/v1")
    app.include_router(reports_router, prefix="/api/v1")
    app.include_router(erpnext_router, prefix="/api/v1")
    app.include_router(governance_router, prefix="/api/v1")
    app.include_router(resumes_router, prefix="/api/v1")
    app.include_router(skill_gaps_router, prefix="/api/v1")
    app.include_router(roadmap_router, prefix="/api/v1")
    app.include_router(performance_router, prefix="/api/v1")
    if settings.MCP_ENABLED:
        app.include_router(mcp_router)

    return app


app = create_application()
