"""The MCP server: transport settings and tools. Add your own tools in _register_tools."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from sse_starlette import EventSourceResponse
from starlette.applications import Starlette

from constants import MCP_PATH, SERVICE_NAME, SIGNED_IN_USER_STATE, SSE_KEEPALIVE_SECONDS
from models.mcp import VerifiedUser


class McpServer:
    """Streamable HTTP at /mcp, stateless (any Cloud Run instance can answer any request).

    Each tool call streams its answer as SSE, which sends headers straight away and a keep-alive comment every
    SSE_KEEPALIVE_SECONDS, so long tool calls survive mcp-simplr's gateway. Keep json_response off for that reason.
    Tools are what an AI client calls with the user's data: treat their arguments as untrusted input.
    """

    def __init__(self) -> None:
        # The SDK builds its SSE responses without a ping argument, so they use this class default.
        EventSourceResponse.DEFAULT_PING_INTERVAL = SSE_KEEPALIVE_SECONDS
        self.mcp = FastMCP(
            SERVICE_NAME,
            streamable_http_path=MCP_PATH,
            stateless_http=True,
            # The SDK's DNS-rebinding check only allows a localhost Host and would refuse every deployed
            # request (421). This server is public and McpAuthGate checks every caller, so turn it off.
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
        self._register_tools()

    def streamable_http_app(self) -> Starlette:
        """The ASGI app to mount at "/" (its own route is /mcp, so /mcp answers without a redirect)."""
        return self.mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(self, _app: FastAPI) -> AsyncIterator[None]:
        """Runs the MCP session manager while the app is up. Mounted apps' lifespans don't run, so main.py sets this."""
        async with self.mcp.session_manager.run():
            yield

    def _register_tools(self) -> None:
        self.mcp.add_tool(self._whoami, name="whoami", description="Who is signed in to this MCP server.")

    @staticmethod
    def _whoami(ctx: Context) -> VerifiedUser:
        """An example tool: McpAuthGate has already checked the caller, so every tool can rely on this user."""
        return getattr(ctx.request_context.request.state, SIGNED_IN_USER_STATE)
