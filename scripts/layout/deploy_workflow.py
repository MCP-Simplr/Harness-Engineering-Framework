"""
The settings block in .github/workflows/mcp-simplr-deploy.yml: one line per setting, each naming its own
Secret or Variable.

The workflow used to hand the whole secrets context to the deploy (`toJSON(secrets)`). GitHub holds runs that
do that for manual approval as possibly malicious, so the deploy never ran. Naming each setting avoids it, and
only settings listed in a `<name>_agent/backend/.env.example` reach the job at all.
"""
from __future__ import annotations

import re
from pathlib import Path

from layout.env_file import read_env_keys
from layout.violation import Violation

WORKFLOW = Path(".github") / "workflows" / "mcp-simplr-deploy.yml"
BLOCK_START = "# settings:start"
BLOCK_END = "# settings:end"
# Every setting reaches sync_deploy_settings.py as SETTING_<NAME>, so it can't clash with the job's own variables.
ENV_PREFIX = "SETTING_"
# GitHub adds its own token to `secrets`; it is never a service setting. The mcp-simplr deploy sets
# MCP_SIMPLR_PUBLIC_URL on the service itself, so a Secret must never stand in for it.
EXCLUDED_NAMES = frozenset({"GITHUB_TOKEN", "MCP_SIMPLR_PUBLIC_URL"})
UPDATE_COMMAND = "just update-deploy-workflow (or: python3 scripts/sync_deploy_settings.py --update-workflow)"
LINE_PATTERN = re.compile(r"^" + ENV_PREFIX + r"([A-Z][A-Z0-9_]*):")


class WorkflowError(ValueError):
    """The workflow file has no settings block (or a broken one)."""


def agent_setting_names(env_example: Path) -> list[str]:
    """The names one `.env.example` adds to the deploy, without the ones the deploy never copies."""
    keys, _ = read_env_keys(env_example)  # malformed lines are the layout check's job, not this one's
    return sorted(set(keys) - EXCLUDED_NAMES)


def setting_names(root: Path) -> list[str]:
    """Every setting name listed in any <name>_agent/backend/.env.example."""
    names: set[str] = set()
    for env_example in sorted(root.glob("*_agent/backend/.env.example")):
        names.update(agent_setting_names(env_example))
    return sorted(names)


def setting_line(name: str) -> str:
    """A Secret wins over a Variable with the same name."""
    return f"{ENV_PREFIX}{name}: ${{{{ secrets.{name} || vars.{name} }}}}"


def _block_bounds(lines: list[str]) -> tuple[int, int]:
    """Line indexes of the start and end markers."""
    starts = [index for index, line in enumerate(lines) if line.strip() == BLOCK_START]
    ends = [index for index, line in enumerate(lines) if line.strip() == BLOCK_END]
    if not starts or not ends:
        raise WorkflowError(f"{WORKFLOW.as_posix()} has no '{BLOCK_START}' ... '{BLOCK_END}' block; "
                            "copy the current workflow from the template (DEPLOY.md)")
    if len(starts) > 1 or len(ends) > 1 or ends[0] < starts[0]:
        raise WorkflowError(f"{WORKFLOW.as_posix()} must have exactly one '{BLOCK_START}' line, "
                            f"followed by one '{BLOCK_END}' line")
    return starts[0], ends[0]


def listed_names(text: str) -> list[str]:
    """The setting names the workflow's block passes to the deploy, in file order.

    Only exact generated lines count: a hand-edited one (another Secret, a fixed value) is treated as not passed.
    """
    lines = text.splitlines()
    start, end = _block_bounds(lines)
    names = []
    for line in lines[start + 1:end]:
        match = LINE_PATTERN.match(line.strip())
        if match and line.strip() == setting_line(match.group(1)):
            names.append(match.group(1))
    return names


def not_passed(root: Path, names: list[str]) -> list[str]:
    """The names the workflow's block doesn't pass. Raises WorkflowError when there is no usable workflow."""
    path = root / WORKFLOW
    if not path.is_file():
        raise WorkflowError(f"{WORKFLOW.as_posix()} isn't in this repo (renamed or moved?): the deploy reads its "
                            "settings block. Keep the workflow at that path (DEPLOY.md)")
    listed = set(listed_names(path.read_text(encoding="utf-8")))
    return [name for name in names if name not in listed]


def render_block(text: str, names: list[str]) -> str:
    """The workflow text with the block holding exactly `names`, indented like the start marker."""
    lines = text.splitlines(keepends=True)
    start, end = _block_bounds([line.rstrip("\r\n") for line in lines])
    indent = lines[start][: len(lines[start]) - len(lines[start].lstrip())]
    block = [f"{indent}{setting_line(name)}\n" for name in sorted(names)]
    return "".join(lines[: start + 1] + block + lines[end:])


def update_workflow(root: Path) -> bool:
    """Rewrite the block from every .env.example. False when there is no workflow or nothing changed."""
    path = root / WORKFLOW
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8")
    updated = render_block(text, setting_names(root))
    if updated == text:
        return False
    # newline="": keep the file's LF line endings on Windows too.
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
    return True


def missing_from_workflow(root: Path, names: list[str]) -> list[Violation]:
    """A violation for each name the workflow doesn't pass. A repo without the workflow doesn't deploy: no check."""
    path = root / WORKFLOW
    if not path.is_file():
        return []
    try:
        missing = not_passed(root, names)
    except WorkflowError as error:
        return [Violation(path, None, str(error))]
    if not missing:
        return []
    return [Violation(path, None, f"the deploy doesn't pass {', '.join(missing)}; run {UPDATE_COMMAND}")]


def unlisted_in_workflow(root: Path) -> list[Violation]:
    """A violation when the block passes names no .env.example lists any more."""
    path = root / WORKFLOW
    if not path.is_file():
        return []
    try:
        listed = listed_names(path.read_text(encoding="utf-8"))
    except WorkflowError:
        return []  # reported by missing_from_workflow
    stale = sorted(set(listed) - set(setting_names(root)))
    if not stale:
        return []
    return [Violation(path, None, f"the deploy still passes {', '.join(stale)}, which no .env.example lists; "
                                  f"run {UPDATE_COMMAND}")]
