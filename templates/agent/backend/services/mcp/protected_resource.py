"""Which address this MCP server advertises as its OAuth resource (RFC 9728)."""
from urllib.parse import urlsplit

from config import get_settings
from constants import MCP_PATH, MCP_SIMPLR_API_BASE, PROTECTED_RESOURCE_METADATA_PATH
from models.mcp import ProtectedResourceMetadata


class ProtectedResource:
    """Customers' sign-ins are bound to the resource URL, so it must be the address clients connect to.

    Deployed through mcp-simplr, that's MCP_SIMPLR_PUBLIC_URL: the service's run.app address, or the owner's own
    domain (https://mcp.example.com/mcp), whose requests arrive through mcp-simplr's gateway with this service's
    own run.app Host. Otherwise (locally, or deployed some other way) it's this server's own address, from the
    request.
    """

    def resource(self, base_url: str) -> str:
        """base_url is the request's own scheme and host, e.g. "http://localhost:8000/"."""
        public_url = get_settings().mcp_simplr_public_url.strip()
        if public_url:
            return public_url
        return base_url.rstrip("/") + MCP_PATH

    def metadata(self, base_url: str) -> ProtectedResourceMetadata:
        return ProtectedResourceMetadata(resource=self.resource(base_url), authorization_servers=[MCP_SIMPLR_API_BASE])

    def metadata_url(self, base_url: str) -> str:
        """Where clients fetch the metadata for this resource: the well-known path plus the resource's path."""
        resource = urlsplit(self.resource(base_url))
        return f"{resource.scheme}://{resource.netloc}{PROTECTED_RESOURCE_METADATA_PATH}{resource.path.rstrip('/')}"
