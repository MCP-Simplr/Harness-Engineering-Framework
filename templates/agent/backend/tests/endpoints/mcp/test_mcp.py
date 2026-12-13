"""/mcp end to end: the sign-in check, then a real streamed tool call."""
import json

import pytest
from fastapi.testclient import TestClient

from main import app
from models.mcp import VerifiedUser, VerifyOutcome, VerifyResult
from services.mcp.simplr_verifier import SimplrVerifier

USER = VerifiedUser(customer_id="cus_1", email="user@example.com", name="Ada")
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
WHOAMI_CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}


@pytest.fixture(scope="module")
def client():
    """One app start for the module: the MCP session manager can run only once per process."""
    with TestClient(app) as started:
        yield started


@pytest.fixture
def verify_as(monkeypatch):
    """Make mcp-simplr's verify answer with the given result, and record the tokens it was asked about."""
    tokens = []

    def answer(result):
        async def verify(_self, token):
            tokens.append(token)
            return result

        monkeypatch.setattr(SimplrVerifier, "verify", verify)
        return tokens

    return answer


def post_mcp(client, headers=None):
    return client.post("/mcp", json=WHOAMI_CALL, headers={**MCP_HEADERS, **(headers or {})})


def sse_messages(response):
    return [json.loads(line.removeprefix("data:").strip()) for line in response.text.splitlines() if line.startswith("data:")]


def test_without_a_token_asks_the_client_to_sign_in(client, verify_as):
    tokens = verify_as(VerifyResult(outcome=VerifyOutcome.VERIFIED, user=USER))
    response = post_mcp(client)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == (
        'Bearer resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp"'
    )
    assert tokens == []


def test_a_rejected_token_asks_the_client_to_sign_in_again(client, verify_as):
    verify_as(VerifyResult(outcome=VerifyOutcome.INVALID_TOKEN))
    response = post_mcp(client, {"Authorization": "Bearer stale"})

    assert response.status_code == 401
    assert 'error="invalid_token"' in response.headers["www-authenticate"]


def test_a_non_ascii_token_is_rejected_without_asking(client, verify_as):
    tokens = verify_as(VerifyResult(outcome=VerifyOutcome.VERIFIED, user=USER))
    response = post_mcp(client, {"Authorization": "Bearer té".encode("latin-1")})

    assert response.status_code == 401
    assert tokens == []


@pytest.mark.parametrize(("outcome", "status"), [(VerifyOutcome.NOT_SUBSCRIBED, 403), (VerifyOutcome.UNAVAILABLE, 503)])
def test_other_outcomes_never_reach_the_tools(client, verify_as, outcome, status):
    verify_as(VerifyResult(outcome=outcome))
    response = post_mcp(client, {"Authorization": "Bearer token"})

    assert response.status_code == status


def test_a_signed_in_tool_call_streams_its_answer(client, verify_as):
    tokens = verify_as(VerifyResult(outcome=VerifyOutcome.VERIFIED, user=USER))
    response = post_mcp(client, {"Authorization": "Bearer good-token"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert tokens == ["good-token"]
    [message] = sse_messages(response)
    assert message["result"]["structuredContent"] == USER.model_dump()


# The MCP app's own route also matches "/mcp\n", so such a path must never get past the sign-in check.
@pytest.mark.parametrize("path", ["/mcp%0A", "/mcp%0D%0A", "/elsewhere", "/mcp/more", "//mcp"])
def test_any_other_path_never_reaches_the_mcp_app(client, verify_as, path):
    tokens = verify_as(VerifyResult(outcome=VerifyOutcome.VERIFIED, user=USER))
    response = client.post(f"http://testserver{path}", json=WHOAMI_CALL, headers=MCP_HEADERS)

    assert response.status_code == 404
    assert tokens == []


def test_a_trailing_slash_needs_sign_in_too(client, verify_as):
    verify_as(VerifyResult(outcome=VerifyOutcome.VERIFIED, user=USER))
    response = client.post("/mcp/", json=WHOAMI_CALL, headers=MCP_HEADERS, follow_redirects=False)

    assert response.status_code == 401


def test_the_health_check_stays_open(client):
    assert client.get("/health").status_code == 200
