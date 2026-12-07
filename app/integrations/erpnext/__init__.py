"""ERPNext Recruitment integration package."""

from app.integrations.erpnext.client import ERPNextClient, ERPNextError

__all__ = ["ERPNextClient", "ERPNextError"]
