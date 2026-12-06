import asyncio

import httpx
import pytest
from pydantic import SecretStr

from config import get_settings
from constants import MCP_SIMPLR_API_BASE, MCP_SIMPLR_VERIFY_PATH
from models.mcp import VerifyOutcome
from services.mcp.simplr_verifier import SimplrVerifier

USER = {"customer_id": "cus_1", "email": "user@example.com", "name": "Ada"}


def verify_with(handler, token="user-token"):
    return asyncio.run(SimplrVerifier(transport=httpx.MockTransport(handler)).verify(token))


def test_sends_the_project_key_and_the_user_token():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["method"] = request.method
        seen["authorization"] = request.headers["authorization"]
        seen["user_token"] = request.headers["x-simplr-user-token"]
        return httpx.Response(200, json=USER)

    result = verify_with(handler)

    assert seen == {
        "url": MCP_SIMPLR_API_BASE + MCP_SIMPLR_VERIFY_PATH,
        "method": "POST",
        "authorization": "Bearer simplr_owner_test_dummy",
        "user_token": "user-token",
    }
    assert result.outcome is VerifyOutcome.VERIFIED
    assert result.user.email == "user@example.com"


@pytest.mark.parametrize(("status", "body", "outcome"), [
    (401, {"detail": "Not a valid OAuth access token."}, VerifyOutcome.INVALID_TOKEN),
    (401, {"detail": "Token was not issued for this project."}, VerifyOutcome.INVALID_TOKEN),
    (401, {"detail": "Invalid or revoked project key."}, VerifyOutcome.UNAVAILABLE),
    (401, {"detail": "Project API key required."}, VerifyOutcome.UNAVAILABLE),
    (403, {"error": "not_subscribed"}, VerifyOutcome.NOT_SUBSCRIBED),
    (402, {"detail": "Auth service is past_due. Check your billing."}, VerifyOutcome.UNAVAILABLE),
    (503, {"detail": "down"}, VerifyOutcome.UNAVAILABLE),
    (200, {"unexpected": True}, VerifyOutcome.UNAVAILABLE),
])
def test_maps_each_answer(status, body, outcome):
    result = verify_with(lambda request: httpx.Response(status, json=body))

    assert result.outcome is outcome
    assert result.user is None


def test_a_network_error_is_unavailable():
    def handler(request):
        raise httpx.ConnectError("no route")

    assert verify_with(handler).outcome is VerifyOutcome.UNAVAILABLE


@pytest.mark.parametrize("key", ["", "not_a_project_key"])
def test_without_a_project_key_nothing_is_sent(monkeypatch, key):
    monkeypatch.setattr(get_settings(), "simplr_project_key", SecretStr(key))
    calls = []

    result = verify_with(lambda request: calls.append(request) or httpx.Response(200, json=USER))

    assert result.outcome is VerifyOutcome.UNAVAILABLE
    assert calls == []


def test_a_token_httpx_cannot_send_is_unavailable_not_an_error():
    assert verify_with(lambda request: httpx.Response(200, json=USER), token="té").outcome is VerifyOutcome.UNAVAILABLE
