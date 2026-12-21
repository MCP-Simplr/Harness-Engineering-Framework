"""The stores' package rules, in one place. Read on 2026-12-21 from:

- OpenAI fields, sign-in and domain check: https://developers.openai.com/plugins/deploy/submission
- OpenAI upload errors and limits: https://developers.openai.com/plugins/deploy/submission-errors
- OpenAI package layout: https://developers.openai.com/plugins/build/plugins
- Claude plugin.json and .mcp.json: https://code.claude.com/docs/en/plugins-reference
- Claude directory checks: https://claude.com/docs/plugins/pre-submission-checklist
"""
import re

PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"

# The only keys the Agent Plugins schemas allow at the top of each file.
MANIFEST_KEYS = {"$schema", "name", "version", "description", "author", "homepage", "repository", "license", "keywords",
                 "extensions"}
MCP_CONFIG_KEYS = {"$schema", "mcpServers"}

# Lower-case words joined by single hyphens, e.g. "acme-reports".
NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_NAME_LENGTH = 64
# https://semver.org: MAJOR.MINOR.PATCH, then an optional -pre-release and +build.
VERSION_PATTERN = re.compile(
    r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?",
    re.ASCII,
)
# OpenAI's field table says 4,000 but its upload error says 1,024; the stricter one is always safe.
MAX_DESCRIPTION_LENGTH = 1024
# "<plugin name>:<skill name>"
MAX_QUALIFIED_SKILL_NAME_LENGTH = 64
MAX_SKILL_DESCRIPTION_LENGTH = 1024

# OpenAI's ZIP limits. "100 MB" is read as decimal, the smaller of the two meanings.
MAX_ZIP_BYTES = 100 * 1000 * 1000
MAX_ZIP_ENTRIES = 5000
MAX_ZIP_ENTRY_BYTES = 100 * 1024 * 1024
MAX_ZIP_UNPACKED_BYTES = 512 * 1024 * 1024
MAX_ZIP_PATH_SEGMENTS = 20
