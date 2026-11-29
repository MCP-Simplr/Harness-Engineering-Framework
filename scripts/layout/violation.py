"""One broken layout rule, printed as `path:line: message`."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Violation:
    """A rule broken at a file (and line, when there is one)."""

    path: Path
    line: int | None
    message: str

    def format(self, root: Path) -> str:
        try:
            shown = self.path.relative_to(root).as_posix()
        except ValueError:
            shown = self.path.as_posix()
        location = f"{shown}:{self.line}" if self.line else shown
        return f"{location}: {self.message}"
