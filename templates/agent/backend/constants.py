"""Fixed values used across this service (timeouts, limits, URLs that aren't secrets). Settings go in config.py."""

SERVICE_NAME = "{{project}}"
#{mcp}

# The MCP server answers at MCP_PATH; clients sign in through mcp-simplr.
MCP_PATH = "/mcp"
MCP_SIMPLR_API_BASE = "https://api.mcp-simplr.au"
MCP_SIMPLR_VERIFY_PATH = "/v1/auth-service/verify"
MCP_SIMPLR_VERIFY_TIMEOUT_SECONDS = 10
# RFC 9728 metadata lives here, plus the resource's path (/.well-known/oauth-protected-resource/mcp).
PROTECTED_RESOURCE_METADATA_PATH = "/.well-known/oauth-protected-resource"
# mcp-simplr's gateway (and Cloudflare in front of it) cuts a stream that sends nothing for 125 s, and a
# request that sends no headers within 100 s. Streams send an SSE comment this often to stay open.
SSE_KEEPALIVE_SECONDS = 15
# Where the sign-in check leaves the verified user for tools (request.state.<this>).
SIGNED_IN_USER_STATE = "simplr_user"
#{/mcp}
