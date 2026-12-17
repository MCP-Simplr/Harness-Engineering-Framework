"""Sign-in check in front of the MCP app: only users mcp-simplr verifies reach it."""
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from constants import MCP_PATH, SIGNED_IN_TOKEN_STATE, SIGNED_IN_USER_STATE
from models.mcp import VerifyOutcome
from services.mcp.protected_resource import ProtectedResource
from services.mcp.simplr_verifier import SimplrVerifier

_BEARER_PREFIX = "bearer "
_GATED_PATHS = frozenset({MCP_PATH, f"{MCP_PATH}/"})  # the MCP app redirects the trailing slash to MCP_PATH


class McpAuthGate:
    """ASGI wrapper around the MCP app. Requests to /mcp need `Authorization: Bearer <token>`:

    - no token, or one mcp-simplr rejects: 401 with `WWW-Authenticate: Bearer resource_metadata="..."` (RFC 9728),
      which is how MCP clients find out where to sign in;
    - signed in but not subscribed to this service: 403;
    - mcp-simplr couldn't be asked: 503 (never let a caller through unchecked).
    The verified user and their token are left in request.state for tools. Any other path gets a 404 and never reaches the MCP app:
    Starlette's /mcp route also matches "/mcp\\n", so a path passed on unchecked could reach the tools.
    Non-HTTP traffic passes straight through.
    """

    def __init__(self, app: ASGIApp, verifier: SimplrVerifier | None = None) -> None:
        self.app = app
        self.verifier = verifier or SimplrVerifier()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["path"] not in _GATED_PATHS:
            await PlainTextResponse("Not Found", status_code=404)(scope, receive, send)
            return
        request = Request(scope)
        response = await self._check(request)
        if response is not None:
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    async def _check(self, request: Request) -> JSONResponse | None:
        """None when the caller may go on (and request.state holds them), else the response to send."""
        token = self._bearer_token(request)
        if not token:
            return self._unauthorized(request, "Sign in required.")
        if not token.isascii():
            return self._unauthorized(request, "Sign in again.", error="invalid_token")
        result = await self.verifier.verify(token)
        if result.outcome is VerifyOutcome.VERIFIED:
            setattr(request.state, SIGNED_IN_USER_STATE, result.user)
            setattr(request.state, SIGNED_IN_TOKEN_STATE, token)
            return None
        if result.outcome is VerifyOutcome.INVALID_TOKEN:
            return self._unauthorized(request, "Sign in again.", error="invalid_token")
        if result.outcome is VerifyOutcome.NOT_SUBSCRIBED:
            return JSONResponse(status_code=403, content={"error": "not_subscribed", "detail": "Approve this service to use it."})
        return JSONResponse(status_code=503, content={"error": "auth_unavailable", "detail": "Sign-in can't be checked right now."})

    @staticmethod
    def _bearer_token(request: Request) -> str:
        """The token from `Authorization: Bearer <token>`, or "" when there isn't one."""
        authorization = request.headers.get("authorization", "")
        if not authorization.lower().startswith(_BEARER_PREFIX):
            return ""
        return authorization[len(_BEARER_PREFIX):].strip()

    @staticmethod
    def _unauthorized(request: Request, detail: str, error: str | None = None) -> JSONResponse:
        metadata_url = ProtectedResource().metadata_url(str(request.base_url))
        challenge = f'Bearer resource_metadata="{metadata_url}"' + (f', error="{error}"' if error else "")
        return JSONResponse(status_code=401, content={"error": "unauthorized", "detail": detail},
                            headers={"WWW-Authenticate": challenge})
