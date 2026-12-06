"""GET /.well-known/oauth-protected-resource (RFC 9728): MCP clients read it to find where to sign in."""
from fastapi import APIRouter, Depends, Request

from constants import MCP_PATH, PROTECTED_RESOURCE_METADATA_PATH
from models.mcp import ProtectedResourceMetadata
from services.mcp.protected_resource import ProtectedResource

router = APIRouter(tags=["mcp"])


# Clients try the path-specific URL first (…/oauth-protected-resource/mcp), then the root one.
@router.get(PROTECTED_RESOURCE_METADATA_PATH, response_model=ProtectedResourceMetadata)
@router.get(PROTECTED_RESOURCE_METADATA_PATH + MCP_PATH, response_model=ProtectedResourceMetadata)
def protected_resource(request: Request, service: ProtectedResource = Depends(ProtectedResource)) -> ProtectedResourceMetadata:
    return service.metadata(str(request.base_url))
