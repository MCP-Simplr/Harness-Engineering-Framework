"""One thing the check found, and one piece of text it looks at."""
from __future__ import annotations

from dataclasses import dataclass

from store_check.rules import FAIL, Rule


@dataclass(frozen=True)
class Finding:
    rule: Rule
    where: str
    message: str
    level_override: str | None = None  # WARN when a FAIL rule couldn't be checked, or only might be broken

    @property
    def level(self) -> str:
        return self.level_override or self.rule.level

    @property
    def blocks(self) -> bool:
        return self.level == FAIL


@dataclass(frozen=True)
class TextItem:
    """Text that an AI client or a store reads.

    `takes_arguments`: $1 and the like are filled in, as in a script or a skill with argument-hint.
    `is_listing`: the plugin's own JSON files, which customers see in the store.
    """

    where: str
    text: str
    is_skill: bool = False
    takes_arguments: bool = False
    is_listing: bool = False

    def at(self, offset: int) -> str:
        """The place of one character, for a finding. Only files have useful line numbers."""
        return f"{self.where}:{self.text.count(chr(10), 0, offset) + 1}" if self.is_skill else self.where
