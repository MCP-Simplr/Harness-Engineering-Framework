from config import get_settings
from constants import MCP_SIMPLR_API_BASE
from services.mcp.protected_resource import ProtectedResource

PUBLIC_URL = "https://demo.mcp-simplr.au/mcp"


def test_falls_back_to_its_own_address():
    service = ProtectedResource()

    assert service.resource("http://localhost:8000/") == "http://localhost:8000/mcp"
    assert service.metadata_url("http://localhost:8000/") == "http://localhost:8000/.well-known/oauth-protected-resource/mcp"


def test_advertises_the_public_url_when_set(monkeypatch):
    monkeypatch.setattr(get_settings(), "mcp_simplr_public_url", PUBLIC_URL)
    service = ProtectedResource()

    metadata = service.metadata("https://demo-agent-123.australia-southeast1.run.app/")

    assert metadata.resource == PUBLIC_URL
    assert metadata.authorization_servers == [MCP_SIMPLR_API_BASE]
    assert service.metadata_url("https://ignored.run.app/") == "https://demo.mcp-simplr.au/.well-known/oauth-protected-resource/mcp"
