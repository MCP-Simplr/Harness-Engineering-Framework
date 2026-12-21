"""Reads plugin/ without refusing anything, so one mistake doesn't hide the others. The build does the strict reading."""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

from plugin_build.plugin_source import HOOKS_DIR, JUNK_NAMES, MANIFEST, MCP_CONFIG, OPENAI
from plugin_build.skill_file import SkillFile
from store_check.finding import TextItem
from store_check.rules import CODE_SUFFIXES

_SKILLS = "skills/"
_ARGUMENT_FIELDS = {"argument-hint", "arguments"}  # front matter of a skill the user can pass words to


def as_object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def json_object(raw: bytes) -> dict:
    """The JSON object, or {} for anything else (the build reports broken JSON)."""
    try:
        return as_object(json.loads(raw))
    except (ValueError, RecursionError):  # ValueError also covers bytes that aren't UTF-8
        return {}


class PluginFiles:
    def __init__(self, root: Path) -> None:
        paths = sorted(
            path for path in root.rglob("*")
            if path.is_file() and not path.is_symlink() and JUNK_NAMES.isdisjoint(path.relative_to(root).parts)
        )
        self.files = {path.relative_to(root).as_posix(): path.read_bytes() for path in paths}
        self.manifest = json_object(self.files.get(MANIFEST, b""))
        self.mcp_config = json_object(self.files.get(MCP_CONFIG, b""))

    @property
    def openai_settings(self) -> dict:
        return as_object(as_object(self.manifest.get("extensions")).get(OPENAI))

    @property
    def listing(self) -> dict:
        return as_object(self.openai_settings.get("interface"))

    def without_hooks(self) -> dict[str, bytes]:
        """What the OpenAI ZIP would hold, for when it can't be built."""
        return {name: raw for name, raw in self.files.items() if not name.startswith(f"{HOOKS_DIR}/")}

    def skill_texts(self) -> list[TextItem]:
        """Every text file under skills/: Claude can be told to read any of them."""
        items = []
        for name, raw in self.files.items():
            if name.startswith(_SKILLS):
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    continue  # an image or a compiled file; the readable-code check covers those
                fields = SkillFile(text).fields or {} if name.endswith("/SKILL.md") else {}
                is_script = PurePosixPath(name).suffix.lower() in CODE_SUFFIXES
                takes_arguments = is_script or not _ARGUMENT_FIELDS.isdisjoint(fields)
                items.append(TextItem(f"plugin/{name}", text, is_skill=True, takes_arguments=takes_arguments))
        return items

    def manifest_texts(self) -> list[TextItem]:
        """Every text in the two JSON files, except notes for the reviewer: those must describe billing honestly."""
        openai = {key: value for key, value in self.openai_settings.items() if key != "review"}
        extensions = {**as_object(self.manifest.get("extensions")), OPENAI: openai}
        shown = {**self.manifest, "extensions": extensions}
        return [
            TextItem(f"plugin/{name}: {path}", text, is_listing=True)
            for name, data in ((MANIFEST, shown), (MCP_CONFIG, self.mcp_config))
            for path, text in self._strings(data)
        ]

    @classmethod
    def _strings(cls, value: object, path: str = "") -> Iterator[tuple[str, str]]:
        if isinstance(value, str):
            yield path, value
        elif isinstance(value, dict):
            for key, child in value.items():
                yield from cls._strings(child, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                yield from cls._strings(child, f"{path}[{index}]")
