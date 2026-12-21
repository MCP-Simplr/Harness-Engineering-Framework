"""Writes dist/claude/, the folder the Claude store reads from a public github.com repo."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from plugin_build.plugin_source import MANIFEST, MCP_CONFIG, PluginSource

_SHARED_FIELDS = ("name", "version", "description", "author", "homepage", "repository", "license", "keywords")
# Claude's plugin.json field <- the OpenAI listing field that holds the same thing.
_LISTING_FIELDS = {
    "displayName": "displayName",
    "icon": "logo",
    "supportUrl": "supportURL",
    "privacyPolicyUrl": "privacyPolicyURL",
    "termsOfServiceUrl": "termsOfServiceURL",
}


class ClaudePackage:
    def __init__(self, source: PluginSource) -> None:
        self.source = source

    def write(self, target: Path) -> None:
        """Copies plugin/ (hooks included), with the two JSON files in Claude's format. target must not exist."""
        for name, path in self.source.files.items():
            if name in (MANIFEST, MCP_CONFIG):
                continue
            copy = target / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, copy)  # keeps the executable bit (Linux and macOS)
        self._write_json(target / ".claude-plugin" / "plugin.json", self.manifest())
        self._write_json(target / ".mcp.json", self.mcp_config())

    def manifest(self) -> dict:
        source = self.source.manifest
        manifest = {field: source[field] for field in _SHARED_FIELDS if field in source}
        for field, listing_field in _LISTING_FIELDS.items():
            if listing_field in self.source.listing:
                manifest[field] = self.source.listing[listing_field]
        if "homepage" in source:
            manifest["documentationUrl"] = source["homepage"]
        return manifest

    def mcp_config(self) -> dict:
        """Claude finds the sign-in addresses itself, from the server's /.well-known/oauth-protected-resource."""
        return {"mcpServers": {self.source.server_name: {"type": "http", "url": self.source.server["url"]}}}

    @staticmethod
    def _write_json(path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
