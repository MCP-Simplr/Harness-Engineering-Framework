"""Checks on the plugin's files: the OpenAI ZIP's contents and readable code."""
from __future__ import annotations

import math
from collections import Counter
from pathlib import PurePosixPath

from plugin_build.plugin_source import HOOKS_DIR, MANIFEST, MCP_CONFIG, OPENAI
from plugin_build.skill_file import SkillFile
from store_check import rules
from store_check.finding import Finding
from store_check.plugin_files import as_object, json_object


class OpenAIZipCheck:
    """`files` is what is really in the ZIP: {name: contents}."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    def check(self) -> list[Finding]:
        return [*self._hooks(), *self._servers()]

    def _hooks(self) -> list[Finding]:
        places = [name for name in self.files
                  if name.startswith(f"{HOOKS_DIR}/") or PurePosixPath(name).name == "hooks.json"]
        manifest = json_object(self.files.get(MANIFEST, b""))
        settings = as_object(as_object(manifest.get("extensions")).get(OPENAI))
        if "hooks" in manifest or "hooks" in settings:
            places.append(f"{MANIFEST}: hooks")
        for name, raw in self.files.items():
            if name.endswith("/SKILL.md") and "hooks" in (SkillFile(raw.decode("utf-8", "replace")).fields or {}):
                places.append(f"{name}: hooks")
        return [Finding(rules.OPENAI_HOOKS, f"plugin/{place}",
                        "would be in the ChatGPT/Codex ZIP; keep hooks in plugin/hooks/, which only Claude gets")
                for place in places]

    def _servers(self) -> list[Finding]:
        servers = as_object(json_object(self.files.get(MCP_CONFIG, b"")).get("mcpServers"))
        if len(servers) <= 1:  # none at all is the build's to report
            return []
        return [Finding(rules.OPENAI_ONE_SERVER, f"plugin/{MCP_CONFIG}",
                        f"has {len(servers)} servers ({', '.join(servers)}); keep one")]


class ReadableCodeCheck:
    def check(self, files: dict[str, bytes]) -> list[Finding]:
        findings = []
        for name, raw in files.items():
            suffix = PurePosixPath(name).suffix.lower()
            problem = self._problem(name, suffix, raw)
            if problem:
                findings.append(Finding(rules.READABLE_CODE, f"plugin/{name}", problem))
            elif suffix in rules.HELD_SUFFIXES:
                findings.append(Finding(rules.READABLE_CODE, f"plugin/{name}", (
                    f"a {suffix} file makes Claude's store wait for a person to look at it; leave it out if you can"),
                    rules.WARN))
        return findings

    def _problem(self, name: str, suffix: str, raw: bytes) -> str | None:
        if raw.startswith(rules.PROGRAM_STARTS):
            return "is a compiled program; include the readable source instead"
        if suffix in rules.IMAGE_STARTS:
            return None if raw.startswith(rules.IMAGE_STARTS[suffix]) else f"isn't really a {suffix} picture"
        if suffix in rules.HELD_SUFFIXES | rules.FONT_SUFFIXES:
            return None
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = "\0"
        if "\0" in text:
            return "is compiled, packed or not UTF-8 text; include the readable source instead"
        if suffix in rules.CODE_SUFFIXES and (rules.MINIFIED_NAME.search(name) or self._is_minified(text)):
            return "looks minified; include the readable source instead"
        if suffix != ".svg" and self._has_packed_data(text):  # an SVG may embed a picture
            return "holds a long run of encoded data that a reviewer can't read"
        return None

    @staticmethod
    def _is_minified(text: str) -> bool:
        lengths = [len(line) for line in text.splitlines() if line.strip()]
        if not lengths:
            return False
        return max(lengths) > rules.MAX_CODE_LINE or sum(lengths) / len(lengths) > rules.MAX_AVERAGE_CODE_LINE

    @classmethod
    def _has_packed_data(cls, text: str) -> bool:
        return any(cls._entropy(run) > rules.PACKED_ENTROPY for run in rules.PACKED_RUN.findall(text))

    @staticmethod
    def _entropy(text: str) -> float:
        """Shannon entropy in bits per character: how random the text looks."""
        return -sum(count / len(text) * math.log2(count / len(text)) for count in Counter(text).values())
