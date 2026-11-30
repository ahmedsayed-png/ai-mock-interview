from typing import Dict
from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Health status response payload."""
    status: str
    environment: str
    version: str
    database: str
    details: Dict[str, str] = {}
