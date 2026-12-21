"""Reads the front matter of a SKILL.md. Stdlib only, so it understands just the YAML that skills use."""
from __future__ import annotations

import re

# "key: value" at the start of a line; nested lines are indented.
_TOP_LEVEL_KEY = re.compile(r"([A-Za-z_][\w-]*):(?:\s+(.*))?")
_BLOCK_MARKERS = re.compile(r"[|>][+-]?\d?")
_FENCE = "---"


class SkillFile:
    """`fields` holds each top-level front matter key with its text; None when there is no front matter."""

    def __init__(self, text: str) -> None:
        self.fields: dict[str, str] | None = None
        self.unquoted_keys: list[str] = []  # their ": " makes the YAML invalid; the value needs quotes
        self.body = text
        lines = text.splitlines()
        if not lines or lines[0].rstrip() != _FENCE:
            return
        for index, line in enumerate(lines[1:], start=1):
            if line.rstrip() == _FENCE:
                self.fields = self._parse(lines[1:index])
                self.body = "\n".join(lines[index + 1:])
                return

    def _parse(self, lines: list[str]) -> dict[str, str]:
        parts: dict[str, list[str]] = {}
        key = None
        for line in lines:
            match = _TOP_LEVEL_KEY.fullmatch(line.rstrip())
            if match:
                key = match.group(1)
                value = (match.group(2) or "").strip()
                if ": " in value and value[0] not in "\"'[{|>":
                    self.unquoted_keys.append(key)
                parts[key] = [] if _BLOCK_MARKERS.fullmatch(value) else [value]
            elif key and line[:1].isspace():  # a continuation of the value above
                parts[key].append(line.strip())
        return {name: " ".join(part for part in values if part).strip("\"' ") for name, values in parts.items()}
