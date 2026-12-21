"""Runs every rule on one repo: plugin/, the packages built from it, and the MCP tools in its *_agent folders."""
from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path

from plugin_build.claude_package import ClaudePackage
from plugin_build.openai_package import OpenAIPackage
from plugin_build.plugin_error import PluginError
from plugin_build.plugin_source import PluginSource
from store_check import rules
from store_check.finding import Finding, TextItem
from store_check.http_client import HttpClient
from store_check.listing_checks import ListingCheck, ReviewLoginCheck
from store_check.package_checks import OpenAIZipCheck, ReadableCodeCheck
from store_check.plugin_files import PluginFiles
from store_check.text_checks import PriceCheck, RemoteInstructionsCheck
from store_check.tool_texts import ToolTexts


class StoreChecker:
    def __init__(self, root: Path, http: HttpClient, api: str, project_key: str) -> None:
        self.plugin_root = root / "plugin"
        self.plugin = PluginFiles(self.plugin_root)
        self.tools = ToolTexts(root)
        self.http = http
        self.review_login = ReviewLoginCheck(http, api, project_key)

    @property
    def instruction_texts(self) -> list[TextItem]:
        """Everything that steers Claude: skills and tool descriptions."""
        return [*self.plugin.skill_texts(), *self.tools.items]

    def check(self) -> list[Finding]:
        """Everything except Claude's review (reviewer.py), which needs Claude Code."""
        zip_files, build_findings = self._build()
        return [
            *build_findings,
            *OpenAIZipCheck(zip_files).check(),
            *ReadableCodeCheck().check(self.plugin.files),
            *PriceCheck().check([*self.instruction_texts, *self.plugin.manifest_texts()]),
            *ListingCheck(self.plugin, self.http).check(),
            *self.review_login.check(),
            *RemoteInstructionsCheck().check(self.instruction_texts),
            *self._unread_tools(),
        ]

    def _build(self) -> tuple[dict[str, bytes], list[Finding]]:
        """Builds both packages in a temporary folder and returns what is in the ZIP; dist/ isn't touched."""
        with tempfile.TemporaryDirectory() as folder:
            zip_path = Path(folder) / "plugin.zip"
            try:
                source = PluginSource(self.plugin_root)
                ClaudePackage(source).write(Path(folder) / "claude")
                OpenAIPackage(source).write(zip_path)
            except PluginError as error:
                findings = [Finding(rules.PACKAGE, "plugin/", problem) for problem in error.problems]
                return self.plugin.without_hooks(), findings
            except RecursionError:
                return self.plugin.without_hooks(), [Finding(rules.PACKAGE, "plugin/", "a JSON file is nested too deeply")]
            with zipfile.ZipFile(zip_path) as archive:
                return {name: archive.read(name) for name in archive.namelist()}, []

    def _unread_tools(self) -> list[Finding]:
        """Says what wasn't checked, so a clean result isn't mistaken for a full one."""
        findings = [
            Finding(rules.REMOTE_INSTRUCTIONS, where, "couldn't be read from the code; check its text by hand, "
                                                      "also for prices and checkout links")
            for where in self.tools.unreadable
        ]
        if not self.tools.tool_count:
            findings.append(Finding(rules.REMOTE_INSTRUCTIONS, "*_agent/backend/",
                                    "no MCP tools found; check your tool descriptions by hand"))
        return findings
