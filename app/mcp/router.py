from typing import Any, Dict
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import ActorContext, require_permission
from app.database.connection import get_db
from app.mcp.server import MCPServer

router = APIRouter(tags=["MCP"])


@router.post("/mcp", summary="JSON-RPC 2.0 MCP Server endpoint")
def mcp_jsonrpc_endpoint(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_permission("mcp:call")),
) -> Dict[str, Any]:
    server = MCPServer(db=db)
    return server.handle_jsonrpc(payload, actor=actor.actor)


@router.get("/mcp/tools", summary="List available MCP tools")
def mcp_list_tools(db: Session = Depends(get_db)) -> Dict[str, Any]:
    server = MCPServer(db=db)
    return {"tools": server.list_tools()}
