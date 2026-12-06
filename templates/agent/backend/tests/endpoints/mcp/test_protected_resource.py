import pytest
from fastapi.testclient import TestClient

from config import get_settings
from constants import MCP_SIMPLR_API_BASE
from main import app


@pytest.mark.parametrize("path", ["/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"])
def test_names_its_own_address_and_mcp_simplr(path):
    response = TestClient(app).get(path)

    assert response.status_code == 200
    assert response.json() == {
        "resource": "http://testserver/mcp",
        "authorization_servers": [MCP_SIMPLR_API_BASE],
        "bearer_methods_supported": ["header"],
    }


def test_names_the_public_url_when_deployed(monkeypatch):
    monkeypatch.setattr(get_settings(), "mcp_simplr_public_url", "https://demo.mcp-simplr.au/mcp")

    response = TestClient(app).get("/.well-known/oauth-protected-resource")

    assert response.json()["resource"] == "https://demo.mcp-simplr.au/mcp"
