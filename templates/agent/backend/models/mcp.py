"""Models for the MCP server: the user mcp-simplr verified, the RFC 9728 resource metadata, and send_feedback's answer."""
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


class FeedbackStatus(str, Enum):
    SENT = "sent"
    CONFIRM_PUBLIC = "confirm_public"  # nothing was sent: ask the user, then call again with confirm_public=true
    NOT_SENT = "not_sent"


class FeedbackResult(BaseModel):
    """send_feedback's answer to the AI client. `message` is always our own plain text, never mcp-simplr's body."""

    status: FeedbackStatus
    message: str
    reference: str | None = None  # the customer's anonymous reference (cust_...), once sent
