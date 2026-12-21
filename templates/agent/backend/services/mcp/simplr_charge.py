"""Charges the signed-in customer for one tool call: POST /v1/payment-service/charge/once on mcp-simplr."""
import asyncio
import logging
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from config import get_settings
from constants import (
    MCP_SIMPLR_API_BASE,
    MCP_SIMPLR_CHARGE_PATH,
    MCP_SIMPLR_CHARGE_RETRY_DELAYS_SECONDS,
    MCP_SIMPLR_CHARGE_TIMEOUT_SECONDS,
    MCP_SIMPLR_SITE_HOST,
)
from models.charge import ChargeResult, ChargeStatus

logger = logging.getLogger(__name__)

_IN_PROGRESS = "charge_in_progress"
_UNCONFIRMED_CODES = ("charge_unconfirmed", "charge_unconfirmed_expired")
# The answers mcp-simplr's contract defines as final. Any other status may come from a proxy after the charge went
# through, so it is retried with the same key and never reported as "nothing was charged".
_FINAL_STATUSES = (200, 400, 401, 402, 403, 409, 422, 429, 501)
_NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, UnicodeEncodeError)  # the request never reached mcp-simplr
# Never name a price or plan in these: OpenAI bans both inside a plugin.
_PAID = "Paid."
_NEEDS_FUNDS = "Nothing was charged. Funds are needed to use this. Show the user this link so they can see how to continue."
_REFUSED = (
    "The payment didn't go through and nothing was charged. The user can check their payment method on mcp-simplr. "
    "If it looks right, the owner of this service needs to look into it."
)
_LIMIT = "A charging limit was reached and nothing was charged. Try again later."
_NOT_CONNECTED = "Nothing was charged: this service isn't connected to the user's account. They need to sign in again."
_NOT_AVAILABLE = "Nothing was charged: payment isn't available right now. Try again later."
_UNCONFIRMED = (
    "The payment couldn't be confirmed, so the user may have been charged. Don't call this tool again until they have "
    "checked their charges on mcp-simplr and asked you to."
)


class SimplrCharge:
    """Never raises: every failure becomes a ChargeResult the AI client can pass on.

    Call charge() once per purchase. Every retry inside it reuses one Idempotency-Key, so it can't charge twice.
    """

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # tests pass an httpx.MockTransport

    async def charge(self, user_token: str, quantity: int = 1, description: str = "") -> ChargeResult:
        """Charges quantity x your project's published price. Deliver the paid work only when the status is PAID."""
        headers = {
            "Authorization": f"Bearer {get_settings().simplr_project_key.get_secret_value()}",
            "X-Simplr-User-Token": user_token,
            "Idempotency-Key": uuid4().hex,
        }
        body = {"quantity": quantity, "description": description}
        may_have_charged = False
        async with httpx.AsyncClient(
            base_url=MCP_SIMPLR_API_BASE, timeout=MCP_SIMPLR_CHARGE_TIMEOUT_SECONDS, transport=self._transport,
        ) as client:
            for delay in (*MCP_SIMPLR_CHARGE_RETRY_DELAYS_SECONDS, None):
                try:
                    response = await client.post(MCP_SIMPLR_CHARGE_PATH, headers=headers, json=body)
                except (httpx.HTTPError, UnicodeEncodeError) as error:  # UnicodeEncodeError: a non-ASCII header value
                    logger.warning("mcp-simplr charge failed: %s", type(error).__name__)
                    may_have_charged = may_have_charged or not isinstance(error, _NEVER_SENT)
                else:
                    if not self._should_retry(response):
                        return self._result(response, may_have_charged)
                    may_have_charged = may_have_charged or self._is_uncertain(response)
                if delay is not None:  # None marks the last attempt
                    await asyncio.sleep(delay)
        logger.error("mcp-simplr charge gave no final answer (may have charged: %s)", may_have_charged)
        return self._unconfirmed() if may_have_charged else self._not_charged(_NOT_AVAILABLE)

    def _should_retry(self, response: httpx.Response) -> bool:
        return response.status_code not in _FINAL_STATUSES or self._json(response).get("error") == _IN_PROGRESS

    def _is_uncertain(self, response: httpx.Response) -> bool:
        """mcp-simplr's own 502/503 (a plain `detail`, no `error` code) say nothing was charged. The rest may hide a charge."""
        body = self._json(response)
        return not (response.status_code in (502, 503) and "detail" in body and "error" not in body)

    def _result(self, response: httpx.Response, may_have_charged: bool) -> ChargeResult:
        """The final answer for this key. Only status codes and `error` codes are logged."""
        if response.status_code == 200:  # 200 always means the money moved, whatever the body holds
            return ChargeResult(status=ChargeStatus.PAID, message=_PAID)
        body = self._json(response)
        if response.status_code == 402:  # settles any earlier uncertain attempt too: this key moved no money
            return self._payment_required(body)
        code = body.get("error")
        logger.warning("mcp-simplr charge answered %s %s", response.status_code, code if isinstance(code, str) else "")
        if may_have_charged or code in _UNCONFIRMED_CODES:
            return self._unconfirmed()
        if response.status_code == 429:
            return self._not_charged(_LIMIT)
        if response.status_code == 403 and (code == "not_subscribed" or "disconnected" in str(body.get("detail"))):
            return self._not_charged(_NOT_CONNECTED)
        # 401: McpAuthGate just checked this user, so it's most likely SIMPLR_PROJECT_KEY. Other 403: project suspended.
        # 409 price_not_set, 422 quantity or amount out of range, 400/501: this service's own setup or code.
        return self._not_charged(_NOT_AVAILABLE)

    def _payment_required(self, body: dict) -> ChargeResult:
        """info_url wins: mcp-simplr sends it to ChatGPT/Codex customers, who must never see a checkout link."""
        link = body["info_url"] if "info_url" in body else body.get("topup_url")
        if self._is_simplr_link(link):
            return ChargeResult(status=ChargeStatus.NEEDS_FUNDS, message=_NEEDS_FUNDS, link=link)
        # No link: no card on file, a declined card, or your own mcp-simplr plan isn't active (check the dashboard).
        logger.warning("mcp-simplr charge answered 402 without a link")
        return self._not_charged(_REFUSED)

    @staticmethod
    def _is_simplr_link(link: object) -> bool:
        """Only an https page on mcp-simplr's own site is ever shown to a customer."""
        if not isinstance(link, str):
            return False
        try:
            parts = urlsplit(link)
        except ValueError:
            return False
        return parts.scheme == "https" and parts.netloc == MCP_SIMPLR_SITE_HOST

    @staticmethod
    def _json(response: httpx.Response) -> dict:
        try:
            body = response.json()
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    @staticmethod
    def _not_charged(message: str) -> ChargeResult:
        return ChargeResult(status=ChargeStatus.NOT_CHARGED, message=message)

    @staticmethod
    def _unconfirmed() -> ChargeResult:
        return ChargeResult(status=ChargeStatus.UNCONFIRMED, message=_UNCONFIRMED)
