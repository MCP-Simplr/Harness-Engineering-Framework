"""/mcp end to end: the sign-in check, then a real streamed tool call."""
import json

import pytest
from fastapi.testclient import TestClient

from main import app
from models.mcp import FeedbackResult, FeedbackStatus, VerifiedUser, VerifyOutcome, VerifyResult
from services.mcp.simplr_feedback import SimplrFeedback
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


def post_mcp(client, headers=None, call=WHOAMI_CALL):
    return client.post("/mcp", json=call, headers={**MCP_HEADERS, **(headers or {})})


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


def test_send_feedback_is_listed_for_ai_clients(client, verify_as):
    verify_as(VerifyResult(outcome=VerifyOutcome.VERIFIED, user=USER))
    response = post_mcp(client, {"Authorization": "Bearer good-token"}, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

    [message] = sse_messages(response)
    [tool] = [tool for tool in message["result"]["tools"] if tool["name"] == "send_feedback"]
    assert "confirm_public" in tool["description"]
    assert tool["inputSchema"]["required"] == ["message"]
    assert tool["inputSchema"]["properties"]["confirm_public"]["default"] is False


def test_every_tool_has_the_annotations_the_stores_require(client, verify_as):
    verify_as(VerifyResult(outcome=VerifyOutcome.VERIFIED, user=USER))
    response = post_mcp(client, {"Authorization": "Bearer good-token"}, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

    [message] = sse_messages(response)
    for tool in message["result"]["tools"]:
        for hint in ("readOnlyHint", "destructiveHint", "openWorldHint"):
            assert isinstance(tool["annotations"].get(hint), bool), f"{tool['name']}: {hint}"


def test_send_feedback_passes_on_the_signed_in_users_token(client, verify_as, monkeypatch):
    verify_as(VerifyResult(outcome=VerifyOutcome.VERIFIED, user=USER))
    sent = []

    async def send(_self, user_token, message, confirm_public):
        sent.append((user_token, message, confirm_public))
        return FeedbackResult(status=FeedbackStatus.SENT, message="Sent.", reference="cust_1a2b3c4d")

    monkeypatch.setattr(SimplrFeedback, "send", send)
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "send_feedback", "arguments": {"message": "Export is broken on big files."}}}
    response = post_mcp(client, {"Authorization": "Bearer good-token"}, call)

    [message] = sse_messages(response)
    assert message["result"]["structuredContent"] == {"status": "sent", "message": "Sent.", "reference": "cust_1a2b3c4d"}
    assert sent == [("good-token", "Export is broken on big files.", False)]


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
