"""API routes for AI Mock Interview Simulator."""

from app.api.routes.interviews import router as interviews_router
from app.api.routes.reports import router as reports_router

__all__ = ["interviews_router", "reports_router"]
