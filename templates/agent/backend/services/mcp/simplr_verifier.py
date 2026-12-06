"""Asks mcp-simplr who signed in: POST /v1/auth-service/verify with this server's project key and the user's token."""
import logging

import httpx
from pydantic import ValidationError

from config import get_settings
from constants import MCP_SIMPLR_API_BASE, MCP_SIMPLR_VERIFY_PATH, MCP_SIMPLR_VERIFY_TIMEOUT_SECONDS
from models.mcp import VerifiedUser, VerifyOutcome, VerifyResult

logger = logging.getLogger(__name__)

# mcp-simplr answers 401 both for a bad user token and for a bad project key; only the latter names the key
# ("Invalid or revoked project key." / "Project API key required.").
_PROJECT_KEY_MARKERS = ("project key", "project api key")
_PROJECT_KEY_PREFIX = "simplr_owner_"


class SimplrVerifier:
    """Never raises: every failure becomes an outcome, so the caller always has an answer to send."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # tests pass an httpx.MockTransport

    async def verify(self, user_token: str) -> VerifyResult:
        project_key = get_settings().simplr_project_key.get_secret_value()
        if not project_key.startswith(_PROJECT_KEY_PREFIX):
            logger.error("SIMPLR_PROJECT_KEY is unset or not a project key (%s...), so no one can sign in to /mcp",
                         _PROJECT_KEY_PREFIX)
            return VerifyResult(outcome=VerifyOutcome.UNAVAILABLE)
        try:
            async with httpx.AsyncClient(
                base_url=MCP_SIMPLR_API_BASE, timeout=MCP_SIMPLR_VERIFY_TIMEOUT_SECONDS, transport=self._transport,
            ) as client:
                response = await client.post(
                    MCP_SIMPLR_VERIFY_PATH,
                    headers={"Authorization": f"Bearer {project_key}", "X-Simplr-User-Token": user_token},
                )
        except (httpx.HTTPError, UnicodeEncodeError) as error:  # UnicodeEncodeError: a non-ASCII header value
            logger.warning("mcp-simplr verify failed: %s", type(error).__name__)
            return VerifyResult(outcome=VerifyOutcome.UNAVAILABLE)
        return self._result(response)

    @staticmethod
    def _result(response: httpx.Response) -> VerifyResult:
        if response.status_code == 200:
            try:
                return VerifyResult(outcome=VerifyOutcome.VERIFIED, user=VerifiedUser.model_validate(response.json()))
            except (ValueError, ValidationError):
                logger.error("mcp-simplr verify returned an unexpected body")
                return VerifyResult(outcome=VerifyOutcome.UNAVAILABLE)
        if response.status_code == 401:
            body = response.text.lower()
            if any(marker in body for marker in _PROJECT_KEY_MARKERS):
                logger.error("mcp-simplr rejected SIMPLR_PROJECT_KEY; check the key in the dashboard")
                return VerifyResult(outcome=VerifyOutcome.UNAVAILABLE)
            return VerifyResult(outcome=VerifyOutcome.INVALID_TOKEN)
        if response.status_code == 403:
            return VerifyResult(outcome=VerifyOutcome.NOT_SUBSCRIBED)
        # 402: your mcp-simplr Auth plan isn't active. 5xx: mcp-simplr is having trouble.
        logger.warning("mcp-simplr verify answered %s", response.status_code)
        return VerifyResult(outcome=VerifyOutcome.UNAVAILABLE)
