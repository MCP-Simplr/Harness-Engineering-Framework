#!/usr/bin/env python3
"""
Creates a new project from templates/ so it starts in the layout scripts/check_layout.py enforces.

Usage (normally via just):
    python scripts/new_project.py agent <name> [--db] [--mcp]   # <name>_agent/, a FastAPI service
    python scripts/new_project.py app <name>            # <name>_app/, a Vite + React app

Also writes .claude/agents/<name>-agent.md (or -app.md), the project's implementation subagent, and for an
agent adds its settings to the deploy workflow's settings block (when the repo has that workflow). Stdlib only.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from layout.deploy_workflow import WORKFLOW, WorkflowError, listed_names, update_workflow  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = REPO_ROOT / "templates"
# Lower-case words joined by single underscores, e.g. "billing" or "price_watch".
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
# Deployed service names are "<owner>-<project>" and Cloud Run caps names at 49 characters.
MAX_NAME_LENGTH = 30
# Optional parts of a template. A line "#{db}" starts a block kept only with --db, "#{/db}" ends it.
FEATURES = ("db", "mcp")
BLOCK_START = re.compile(r"^#\{([a-z]+)\}$")
BLOCK_END = re.compile(r"^#\{/([a-z]+)\}$")
# Paths (relative to the template) that only a project with that feature gets.
FEATURE_ONLY_PATHS = {
    "db": (Path("backend") / "db",),
    "mcp": (
        Path("backend") / "services" / "mcp",
        Path("backend") / "endpoints" / "mcp",
        Path("backend") / "models" / "mcp.py",
        Path("backend") / "models" / "charge.py",
        Path("backend") / "tests" / "services" / "mcp",
        Path("backend") / "tests" / "endpoints" / "mcp",
    ),
}
SKIPPED_NAMES = {"__pycache__", ".pytest_cache", "node_modules"}


class TemplateError(ValueError):
    """A bad project name, an existing target, or a malformed template."""


def validate_name(name: str) -> None:
    if name.endswith("_agent") or name.endswith("_app"):
        raise TemplateError(f"give the name without the suffix, e.g. {name.rsplit('_', 1)[0]!r}")
    if not NAME_PATTERN.match(name):
        raise TemplateError(f"{name!r}: use lower-case letters, digits and single underscores, starting with a letter")
    if len(name) > MAX_NAME_LENGTH:
        raise TemplateError(f"{name!r} is longer than {MAX_NAME_LENGTH} characters")


def render(text: str, values: dict[str, str], features: frozenset[str]) -> str:
    """Keep each #{feature} ... #{/feature} block only if that feature is on, then fill in {{placeholders}}."""
    kept = []
    open_block = None
    for line in text.splitlines(keepends=True):
        marker = line.strip()
        start, end = BLOCK_START.match(marker), BLOCK_END.match(marker)
        if start:
            if open_block or start.group(1) not in FEATURES:
                raise TemplateError(f"unexpected {marker} (blocks can't nest; features: {', '.join(FEATURES)})")
            open_block = start.group(1)
        elif end:
            if end.group(1) != open_block:
                raise TemplateError(f"{marker} doesn't close an open block")
            open_block = None
        elif open_block is None or open_block in features:
            kept.append(line)
    if open_block:
        raise TemplateError(f"unclosed #{{{open_block}}} block")
    rendered = "".join(kept)
    for key, value in values.items():
        rendered = rendered.replace("{{" + key + "}}", value)
    return rendered


def template_files(source: Path, features: frozenset[str]) -> list[Path]:
    excluded = []
    for feature, paths in FEATURE_ONLY_PATHS.items():
        if feature not in features:
            excluded.extend(paths)
    files = []
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if not path.is_file() or SKIPPED_NAMES.intersection(relative.parts):
            continue
        if any(relative.is_relative_to(excluded_path) for excluded_path in excluded):
            continue
        files.append(relative)
    return files


def write_file(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    # newline="": keep the template's LF line endings on Windows too.
    with target.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def create_project(kind: str, name: str, with_db: bool, root: Path = REPO_ROOT, with_mcp: bool = False) -> list[Path]:
    """Write the project and its subagent file under root; return every path written."""
    validate_name(name)
    if kind != "agent" and (with_db or with_mcp):
        raise TemplateError("--db and --mcp are for agents only")
    chosen = set()
    if with_db:
        chosen.add("db")
    if with_mcp:
        chosen.add("mcp")
    features = frozenset(chosen)
    project = f"{name}_{kind}"
    slug = project.replace("_", "-")
    target = root / project
    subagent = root / ".claude" / "agents" / f"{slug}.md"
    for existing in (target, subagent):
        if existing.exists():
            raise TemplateError(f"{existing.relative_to(root).as_posix()} already exists")
    workflow = root / WORKFLOW
    if kind == "agent" and workflow.is_file():
        try:
            listed_names(workflow.read_text(encoding="utf-8"))
        except WorkflowError as error:  # checked first, so nothing is written for a broken workflow
            raise TemplateError(str(error)) from error
    values = {"name": name, "project": project, "slug": slug}
    source = TEMPLATES / kind
    written = []
    for relative in template_files(source, features):
        text = render((source / relative).read_text(encoding="utf-8"), values, features)
        write_file(target / relative, text)
        written.append(target / relative)
    write_file(subagent, render((TEMPLATES / "subagents" / f"{kind}.md").read_text(encoding="utf-8"), values, features))
    written.append(subagent)
    if kind == "agent" and update_workflow(root):
        written.append(workflow)
    return written


def next_steps(kind: str, name: str, with_mcp: bool = False) -> str:
    project = f"{name}_{kind}"
    if kind == "agent":
        run = f"  cp {project}/backend/.env.example {project}/backend/.env\n  just test-agent {name}\n  just run-agent {name}"
        if (REPO_ROOT / WORKFLOW).is_file():
            run += f"\n  Commit {WORKFLOW.as_posix()} with the new project: its settings block now lists {project}'s settings."
        if with_mcp:
            run += (f"\n  Set SIMPLR_PROJECT_KEY in {project}/backend/.env to your mcp-simplr project key, and add it as a"
                    "\n  GitHub Secret with the same name for deploys: gh secret set SIMPLR_PROJECT_KEY (DEPLOY.md, MCP servers).")
    else:
        run = f"  (cd {project} && npm install)\n  just run-app {name}"
    return (f"Created {project}/ and .claude/agents/{project.replace('_', '-')}.md.\n\nNext:\n{run}\n"
            f"  Add a {project} row to the workspace map in CLAUDE.md.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    kinds = parser.add_subparsers(dest="kind", required=True)
    agent = kinds.add_parser("agent", help="a FastAPI service: <name>_agent/")
    agent.add_argument("name")
    agent.add_argument("--db", action="store_true", help="add db/models, db/repositories and a DATABASE_URL setting")
    agent.add_argument("--mcp", action="store_true", help="add an MCP server at /mcp, signed in through mcp-simplr")
    app = kinds.add_parser("app", help="a Vite + React app: <name>_app/")
    app.add_argument("name")
    args = parser.parse_args()
    try:
        create_project(args.kind, args.name, with_db=getattr(args, "db", False), with_mcp=getattr(args, "mcp", False))
    except TemplateError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    print(next_steps(args.kind, args.name, with_mcp=getattr(args, "mcp", False)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
