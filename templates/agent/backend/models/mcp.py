"""Models for the MCP server's sign-in: the user mcp-simplr verified, and the RFC 9728 resource metadata."""
from enum import Enum

from pydantic import BaseModel


class VerifiedUser(BaseModel):
    """The signed-in user, as mcp-simplr's /v1/auth-service/verify returns them."""

    customer_id: str
    email: str
    name: str | None = None


class VerifyOutcome(str, Enum):
    VERIFIED = "verified"
    INVALID_TOKEN = "invalid_token"  # missing, expired, revoked, or issued for another address: sign in again
    NOT_SUBSCRIBED = "not_subscribed"  # a valid sign-in, but the user hasn't approved this service
    UNAVAILABLE = "unavailable"  # mcp-simplr couldn't answer, or rejected this server's own project key


class VerifyResult(BaseModel):
    outcome: VerifyOutcome
    user: VerifiedUser | None = None


class ProtectedResourceMetadata(BaseModel):
    """GET /.well-known/oauth-protected-resource: tells MCP clients to sign in through mcp-simplr."""

    resource: str
    authorization_servers: list[str]
    bearer_methods_supported: list[str] = ["header"]
