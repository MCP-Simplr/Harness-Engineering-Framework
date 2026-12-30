#!/usr/bin/env python3
"""
Checks that every `<name>_agent` / `<name>_app` project follows the template layout
(.claude/rules/project-layout.md). Stdlib only, so it runs anywhere Python 3.10+ does.

Usage:
    python scripts/check_layout.py                 # every project in the repo
    python scripts/check_layout.py demo_agent      # only the named projects
    python scripts/check_layout.py --hook          # Claude Code PostToolUse hook (tool call JSON on stdin)

Exit codes: 0 clean, 1 violations found (2 in --hook mode, which feeds them back to Claude),
2 bad arguments.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# `python -I` (used by the hook) leaves the script's own folder off sys.path; layout/ lives here.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from layout.agent_checker import AgentChecker  # noqa: E402  (needs the sys.path line above)
from layout.app_checker import AppChecker  # noqa: E402
from layout.deploy_workflow import agent_setting_names, missing_from_workflow, unlisted_in_workflow  # noqa: E402
from layout.violation import Violation  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENT_SUFFIX = "_agent"
APP_SUFFIX = "_app"
# A top-level folder holding any of these is a project, so it must be named *_agent or *_app.
PROJECT_MARKERS = ("backend", "pyproject.toml", "package.json")
IGNORED_TOP_LEVEL = {"node_modules", "templates"}
HOOK_BLOCKING_EXIT = 2


def is_project_name(name: str) -> bool:
    return name.endswith(AGENT_SUFFIX) or name.endswith(APP_SUFFIX)


def check_project(project: Path) -> list[Violation]:
    if project.name.endswith(AGENT_SUFFIX):
        return AgentChecker(project).check() + check_deploy_settings(project)
    return AppChecker(project).check()


def check_deploy_settings(agent: Path) -> list[Violation]:
    """Every setting in the agent's .env.example must be passed by the deploy workflow (if the repo has one)."""
    env_example = agent / "backend" / ".env.example"
    if not env_example.is_file():
        return []  # AgentChecker reports the missing file
    return missing_from_workflow(agent.parent, agent_setting_names(env_example))


def check_repo(root: Path) -> list[Violation]:
    """Check every project folder, and flag project-looking folders with the wrong name."""
    violations = []
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        if folder.name.startswith(".") or folder.name in IGNORED_TOP_LEVEL:
            continue
        if is_project_name(folder.name):
            violations += check_project(folder)
        elif any((folder / marker).exists() for marker in PROJECT_MARKERS):
            violations.append(Violation(folder, None, "project folders are named <name>_agent or <name>_app "
                                                      "(create them with just new-agent / just new-app)"))
    return violations + unlisted_in_workflow(root)


def project_for_file(root: Path, file_path: str) -> Path | None:
    """The top-level *_agent/*_app folder a file belongs to, or None for any other file."""
    try:
        relative = Path(file_path).resolve().relative_to(root)
    except ValueError:
        return None
    if len(relative.parts) < 2 or not is_project_name(relative.parts[0]):
        return None
    project = root / relative.parts[0]
    return project if project.is_dir() else None


def run_hook(root: Path) -> int:
    """PostToolUse: after a Write/Edit inside a project, report that project's violations to Claude."""
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    tool_input = payload.get("tool_input") if isinstance(payload, dict) else None
    file_path = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    project = project_for_file(root, file_path) if isinstance(file_path, str) and file_path else None
    if project is None:
        return 0
    violations = check_project(project)
    if not violations:
        return 0
    print(f"Layout check failed for {project.name}/ (rules: .claude/rules/project-layout.md):", file=sys.stderr)
    for violation in violations:
        print(f"  {violation.format(root)}", file=sys.stderr)
    return HOOK_BLOCKING_EXIT


def run_cli(root: Path, names: list[str]) -> int:
    if not names:
        violations = check_repo(root)
    else:
        unknown = [name for name in names if not is_project_name(name) or not (root / name).is_dir()]
        if unknown:
            print(f"Not a *_agent/*_app folder in {root}: {', '.join(unknown)}", file=sys.stderr)
            return 2
        violations = [violation for name in names for violation in check_project(root / name)]
    for violation in violations:
        print(violation.format(root))
    if violations:
        print(f"\n{len(violations)} layout problem(s). Rules: .claude/rules/project-layout.md")
        return 1
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("projects", nargs="*", help="project folders to check (default: all)")
    parser.add_argument("--hook", action="store_true", help="run as a Claude Code PostToolUse hook")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.hook:
        return run_hook(root)
    return run_cli(root, args.projects)


if __name__ == "__main__":
    sys.exit(main())
