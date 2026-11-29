"""Reads the setting names from a `.env.example` file."""
from __future__ import annotations

import re
from pathlib import Path

from layout.violation import Violation

# Upper-case env var names only, e.g. DATABASE_URL.
KEY_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]*$")


def read_env_keys(path: Path) -> tuple[dict[str, int], list[Violation]]:
    """Return {KEY: line number} for every `KEY=value` line, plus any malformed or repeated lines."""
    keys: dict[str, int] = {}
    violations: list[Violation] = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        line = line.removeprefix("export ").strip()
        if "=" not in line:
            violations.append(Violation(path, line_number, "expected KEY=value"))
            continue
        key = line.split("=", 1)[0].strip()
        if not KEY_PATTERN.match(key):
            violations.append(Violation(path, line_number, f"{key!r} is not an upper-case setting name"))
        elif key in keys:
            violations.append(Violation(path, line_number, f"{key} is listed twice (first on line {keys[key]})"))
        else:
            keys[key] = line_number
    return keys, violations
