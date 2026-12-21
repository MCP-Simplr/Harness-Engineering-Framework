"""Claude reads the skill and tool texts for rule 2F, which patterns alone can't judge.

Uses the `claude` command (Claude Code) when it is installed, with no tools, settings, plugins or memory: it can only
answer. Every answer is checked against the texts, so a made-up quote is dropped.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from store_check import rules
from store_check.finding import Finding, TextItem
from store_check.plugin_files import as_object

_PROMPT = Path(__file__).with_name("reviewer_prompt.md")
_MODEL = "sonnet"
_TIMEOUT_SECONDS = 300
_ANSWER_FIELDS = ("where", "quote", "reason")
_ANSWER_SCHEMA = {
    "type": "object",
    "properties": {"findings": {"type": "array", "items": {
        "type": "object", "properties": {name: {"type": "string"} for name in _ANSWER_FIELDS},
        "required": list(_ANSWER_FIELDS), "additionalProperties": False,
    }}},
    "required": ["findings"], "additionalProperties": False,
}


class ReviewUnavailable(Exception):
    """The review didn't run; the message says why."""


def ask_claude(texts: str) -> dict:
    """One question to Claude Code. Returns its structured answer."""
    command = shutil.which("claude")
    if not command:
        raise ReviewUnavailable("Claude Code isn't installed here")
    arguments = [
        command, "--print", "--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--tools", "",
        "--model", _MODEL, "--system-prompt-file", str(_PROMPT),  # a file: Windows cuts a multi-line argument short
        "--output-format", "json", "--json-schema", json.dumps(_ANSWER_SCHEMA),
    ]
    try:
        with tempfile.TemporaryDirectory() as empty_folder:  # so it doesn't see this repo
            done = subprocess.run(arguments, input=texts, capture_output=True, encoding="utf-8", cwd=empty_folder,
                                  timeout=_TIMEOUT_SECONDS, check=False)
        answer = as_object(json.loads(done.stdout))
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        raise ReviewUnavailable(f"Claude Code gave no usable answer ({type(error).__name__})") from error
    if answer.get("is_error") or not isinstance(answer.get("structured_output"), dict):
        raise ReviewUnavailable("Claude Code gave no usable answer; check that `claude` works and is signed in")
    return answer["structured_output"]


class InstructionReview:
    def __init__(self, ask: Callable[[str], dict] = ask_claude) -> None:
        self.ask = ask

    def check(self, items: list[TextItem]) -> list[Finding]:
        """Raises ReviewUnavailable when Claude can't be asked."""
        texts = json.dumps([{"where": item.where, "text": item.text} for item in items], ensure_ascii=False)
        answers = self.ask(texts).get("findings")
        if not isinstance(answers, list):
            raise ReviewUnavailable("Claude Code's answer had no findings list")
        return [finding for answer in answers if (finding := self._finding(as_object(answer), items))]

    @staticmethod
    def _finding(answer: dict, items: list[TextItem]) -> Finding | None:
        """None unless the quote really is in the text it names."""
        where, quote, reason = (str(answer.get(name, "")) for name in _ANSWER_FIELDS)
        quote = " ".join(quote.split())
        named = (item for item in items if item.where == where)
        if not quote or not any(quote in " ".join(item.text.split()) for item in named):
            return None
        return Finding(rules.REMOTE_INSTRUCTIONS, where, f'Claude\'s review: "{quote}": {" ".join(reason.split())}')
