"""The MCP server: transport settings and tools. Add your own tools in _register_tools."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from sse_starlette import EventSourceResponse
from starlette.applications import Starlette

from constants import MCP_PATH, SERVICE_NAME, SIGNED_IN_TOKEN_STATE, SIGNED_IN_USER_STATE, SSE_KEEPALIVE_SECONDS
from models.mcp import FeedbackResult, VerifiedUser
from services.mcp.simplr_feedback import SimplrFeedback

_SEND_FEEDBACK_DESCRIPTION = (
    "Send the user's feedback about this service (a problem, a bug or a suggestion) to its owner, who receives it "
    "as a GitHub issue showing an anonymous reference instead of the user's name or email. Call it only when the "
    "user asks to send feedback, with the message they want sent; don't add their name, email or other personal "
    "details. If the answer's status is confirm_public, nothing was sent: show the user the answer's message word "
    "for word and ask whether to go ahead. Only if they agree, call again with the same message and "
    "confirm_public=true. Never set confirm_public=true without asking them first. Otherwise tell the user the "
    "answer's message."
)


class McpServer:
    """Streamable HTTP at /mcp, stateless (any Cloud Run instance can answer any request).

    Each tool call streams its answer as SSE, which sends headers straight away and a keep-alive comment every
    SSE_KEEPALIVE_SECONDS, so long tool calls survive mcp-simplr's gateway. Keep json_response off for that reason.
    Tools are what an AI client calls with the user's data: treat their arguments as untrusted input.
    """

    def __init__(self, feedback: SimplrFeedback | None = None) -> None:
        self.feedback = feedback or SimplrFeedback()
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
        """OpenAI refuses a plugin when any tool lacks accurate annotations, so set all three hints on yours too."""
        self.mcp.add_tool(
            self._whoami, name="whoami", description="Who is signed in to this MCP server.",
            annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        )
        # openWorldHint: it can post publicly, as an issue in your GitHub repo.
        self.mcp.add_tool(
            self._send_feedback, name="send_feedback", description=_SEND_FEEDBACK_DESCRIPTION,
            annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True),
        )

    @staticmethod
    def _whoami(ctx: Context) -> VerifiedUser:
        """An example tool: McpAuthGate has already checked the caller, so every tool can rely on this user."""
        return getattr(ctx.request_context.request.state, SIGNED_IN_USER_STATE)

    async def _send_feedback(
        self,
        message: Annotated[str, Field(description="The feedback, in the user's words: 10 to 4,000 characters.")],
        ctx: Context,
        confirm_public: Annotated[bool, Field(
            description="True only after the user agreed to this feedback being posted publicly.")] = False,
    ) -> FeedbackResult:
        """Files the message as an issue in the owner's GitHub repo, through mcp-simplr, as the signed-in user."""
        user_token = getattr(ctx.request_context.request.state, SIGNED_IN_TOKEN_STATE)
        return await self.feedback.send(user_token, message, confirm_public)
