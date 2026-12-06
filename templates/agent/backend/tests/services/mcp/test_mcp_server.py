from sse_starlette import EventSourceResponse

import services.mcp.mcp_server as mcp_server_module
from constants import SSE_KEEPALIVE_SECONDS
from services.mcp.mcp_server import McpServer

# mcp-simplr's gateway closes a stream that has sent nothing for 125 s; a ping at least every 60 s keeps it open.
GATEWAY_SAFE_PING_SECONDS = 60


def test_keepalive_is_often_enough_for_the_gateway():
    assert 0 < SSE_KEEPALIVE_SECONDS <= GATEWAY_SAFE_PING_SECONDS


def test_the_server_sets_the_sse_ping_interval(monkeypatch):
    """A value unlike sse-starlette's own default (15), so this fails if McpServer stops setting it."""
    monkeypatch.setattr(EventSourceResponse, "DEFAULT_PING_INTERVAL", EventSourceResponse.DEFAULT_PING_INTERVAL)
    monkeypatch.setattr(mcp_server_module, "SSE_KEEPALIVE_SECONDS", 7)

    McpServer()

    assert EventSourceResponse(content=iter([])).ping_interval == 7


def test_is_stateless_and_streams():
    settings = McpServer().mcp.settings

    assert settings.stateless_http is True
    assert settings.json_response is False
    assert settings.transport_security.enable_dns_rebinding_protection is False
