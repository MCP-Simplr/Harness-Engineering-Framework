#!/usr/bin/env python3
"""
Creates a new project from templates/ so it starts in the layout scripts/check_layout.py enforces.

Usage (normally via just):
    python scripts/new_project.py agent <name> [--db]   # <name>_agent/, a FastAPI service
    python scripts/new_project.py app <name>            # <name>_app/, a Vite + React app

Also writes .claude/agents/<name>-agent.md (or -app.md), the project's implementation subagent.
Stdlib only.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = REPO_ROOT / "templates"
# Lower-case words joined by single underscores, e.g. "billing" or "price_watch".
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
# Deployed service names are "<owner>-<project>" and Cloud Run caps names at 49 characters.
MAX_NAME_LENGTH = 30
DB_START = "#{db}"
DB_END = "#{/db}"
DB_ONLY_PATHS = (Path("backend") / "db",)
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


def render(text: str, values: dict[str, str], with_db: bool) -> str:
    """Keep or drop #{db} ... #{/db} blocks, then fill in {{placeholders}}."""
    kept = []
    in_db_block = False
    for line in text.splitlines(keepends=True):
        marker = line.strip()
        if marker == DB_START:
            in_db_block = True
        elif marker == DB_END:
            in_db_block = False
        elif with_db or not in_db_block:
            kept.append(line)
    if in_db_block:
        raise TemplateError(f"unclosed {DB_START} block")
    rendered = "".join(kept)
    for key, value in values.items():
        rendered = rendered.replace("{{" + key + "}}", value)
    return rendered


def template_files(source: Path, with_db: bool) -> list[Path]:
    files = []
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if not path.is_file() or SKIPPED_NAMES.intersection(relative.parts):
            continue
        if not with_db and any(relative.is_relative_to(db_path) for db_path in DB_ONLY_PATHS):
            continue
        files.append(relative)
    return files


def write_file(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    # newline="": keep the template's LF line endings on Windows too.
    with target.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def create_project(kind: str, name: str, with_db: bool, root: Path = REPO_ROOT) -> list[Path]:
    """Write the project and its subagent file under root; return every path written."""
    validate_name(name)
    project = f"{name}_{kind}"
    slug = project.replace("_", "-")
    target = root / project
    subagent = root / ".claude" / "agents" / f"{slug}.md"
    for existing in (target, subagent):
        if existing.exists():
            raise TemplateError(f"{existing.relative_to(root).as_posix()} already exists")
    values = {"name": name, "project": project, "slug": slug}
    source = TEMPLATES / kind
    written = []
    for relative in template_files(source, with_db):
        text = render((source / relative).read_text(encoding="utf-8"), values, with_db)
        write_file(target / relative, text)
        written.append(target / relative)
    write_file(subagent, render((TEMPLATES / "subagents" / f"{kind}.md").read_text(encoding="utf-8"), values, with_db))
    written.append(subagent)
    return written


def next_steps(kind: str, name: str) -> str:
    project = f"{name}_{kind}"
    if kind == "agent":
        run = f"  cp {project}/backend/.env.example {project}/backend/.env\n  just test-agent {name}\n  just run-agent {name}"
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
    app = kinds.add_parser("app", help="a Vite + React app: <name>_app/")
    app.add_argument("name")
    args = parser.parse_args()
    try:
        create_project(args.kind, args.name, with_db=getattr(args, "db", False))
    except TemplateError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    print(next_steps(args.kind, args.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
