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
# ...and the token it verified, which the send_feedback tool passes on to mcp-simplr.
SIGNED_IN_TOKEN_STATE = "simplr_user_token"
# send_feedback files the customer's message as an issue in your GitHub repo, through mcp-simplr (DEPLOY.md).
MCP_SIMPLR_FEEDBACK_PATH = "/v1/feedback-service/feedback"
# mcp-simplr makes several GitHub calls per feedback, each with its own 10 s limit.
MCP_SIMPLR_FEEDBACK_TIMEOUT_SECONDS = 45
# Charging the customer (services/mcp/simplr_charge.py).
MCP_SIMPLR_CHARGE_PATH = "/v1/payment-service/charge/once"
MCP_SIMPLR_CHARGE_TIMEOUT_SECONDS = 30
# Waits between tries of one charge. With the timeout, at most about 2.5 minutes of a tool call's 5.
MCP_SIMPLR_CHARGE_RETRY_DELAYS_SECONDS = (2, 5, 15)
# The only site whose payment and information pages a tool may show to a customer.
MCP_SIMPLR_SITE_HOST = "mcp-simplr.au"
# OpenAI's domain check fetches this exact path. https://developers.openai.com/plugins/deploy/submission
OPENAI_CHALLENGE_PATH = "/.well-known/openai-apps-challenge"
#{/mcp}
