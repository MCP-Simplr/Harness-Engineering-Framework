"""Sends a customer's feedback to mcp-simplr, which files it as an issue in your GitHub repo (DEPLOY.md, "Customer feedback")."""
import logging
import re

import httpx

from config import get_settings
from constants import MCP_SIMPLR_API_BASE, MCP_SIMPLR_FEEDBACK_PATH, MCP_SIMPLR_FEEDBACK_TIMEOUT_SECONDS
from models.mcp import FeedbackResult, FeedbackStatus

logger = logging.getLogger(__name__)

_REFERENCE = re.compile(r"cust_[0-9a-f]{8}")
_PUBLIC_NOTICE = (
    "This service's code is public on GitHub, so this feedback will be posted publicly there. "
    "It will show an anonymous reference, not your name or email, but anyone can read the message. "
    "Leave out anything private."
)
_NOT_SENT_PLAIN = "Feedback can't be sent right now. Try again later."
# Our own wording for each mcp-simplr error code. Their bodies are never passed on to the AI client.
_MESSAGES = {
    "feedback_off": "The owner of this service hasn't turned on feedback.",
    "feedback_app_not_installed": "The owner of this service hasn't finished setting up feedback yet.",
    "feedback_refused_public": "Feedback can't be sent: the owner of this service needs to check their feedback setting.",
    "feedback_repo_changed": "Feedback can't be sent: the owner of this service needs to check their feedback setting.",
    "feedback_limit_reached": "You've sent the most feedback allowed in 24 hours. Try again later.",
}
_TOO_SHORT_OR_LONG = "The message must be 10 to 4,000 characters."


class SimplrFeedback:
    """Never raises: every failure becomes a plain message, so the AI client always has something to tell the user."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # tests pass an httpx.MockTransport

    async def send(self, user_token: str, message: str, confirm_public: bool) -> FeedbackResult:
        project_key = get_settings().simplr_project_key.get_secret_value()
        try:
            async with httpx.AsyncClient(
                base_url=MCP_SIMPLR_API_BASE, timeout=MCP_SIMPLR_FEEDBACK_TIMEOUT_SECONDS, transport=self._transport,
            ) as client:
                response = await client.post(
                    MCP_SIMPLR_FEEDBACK_PATH,
                    headers={"Authorization": f"Bearer {project_key}", "X-Simplr-User-Token": user_token},
                    json={"message": message, "confirm_public": confirm_public},
                )
        except (httpx.HTTPError, UnicodeEncodeError) as error:
            logger.warning("mcp-simplr feedback failed: %s", type(error).__name__)
            return self._not_sent(_NOT_SENT_PLAIN)
        return self._result(response)

    def _result(self, response: httpx.Response) -> FeedbackResult:
        """Only the status code and the `error` / `status` codes are read; the message text is never logged."""
        body = self._json(response)
        if response.status_code == 200:
            return self._answer(body)
        if response.status_code == 422:
            return self._not_sent(_TOO_SHORT_OR_LONG)
        code = body.get("error")
        if response.status_code in (409, 429) and code in _MESSAGES:
            return self._not_sent(_MESSAGES[code])
        # 401/403: the gate checked this user moments ago, so it's most likely this server's project key.
        # 402: your mcp-simplr plan isn't active. 503: feedback is off at mcp-simplr. 5xx: mcp-simplr or GitHub trouble.
        logger.warning("mcp-simplr feedback answered %s %s", response.status_code, code if isinstance(code, str) else "")
        return self._not_sent(_NOT_SENT_PLAIN)

    def _answer(self, body: dict) -> FeedbackResult:
        status = body.get("status")
        if status == "confirm_public":
            return FeedbackResult(status=FeedbackStatus.CONFIRM_PUBLIC, message=_PUBLIC_NOTICE)
        reference = body.get("reference")
        if status == "filed" and isinstance(reference, str) and _REFERENCE.fullmatch(reference):
            return FeedbackResult(
                status=FeedbackStatus.SENT, reference=reference,
                message=f"Sent to the owner of this service. Your reference is {reference}.",
            )
        logger.error("mcp-simplr feedback returned an unexpected body")
        return self._not_sent(_NOT_SENT_PLAIN)

    @staticmethod
    def _json(response: httpx.Response) -> dict:
        try:
            body = response.json()
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    @staticmethod
    def _not_sent(message: str) -> FeedbackResult:
        return FeedbackResult(status=FeedbackStatus.NOT_SENT, message=message)
