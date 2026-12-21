"""App wiring only: build the FastAPI app and include each endpoints router."""
import logging

from fastapi import FastAPI

from config import get_settings
from constants import SERVICE_NAME
from endpoints.health.health import router as health_router
#{mcp}
from endpoints.mcp.openai_challenge import router as openai_challenge_router
from endpoints.mcp.protected_resource import router as protected_resource_router
from services.mcp.mcp_auth_gate import McpAuthGate
from services.mcp.mcp_server import McpServer
#{/mcp}

logging.basicConfig(level=get_settings().log_level)

app = FastAPI(title=SERVICE_NAME)
app.include_router(health_router)
#{mcp}
app.include_router(protected_resource_router)
app.include_router(openai_challenge_router)

mcp_server = McpServer()
app.router.lifespan_context = mcp_server.lifespan
# Mounted last, at "/": the routes above match first, and the MCP app's own /mcp route needs no redirect.
app.mount("/", McpAuthGate(mcp_server.streamable_http_app()))
#{/mcp}
