#!/usr/bin/env python3
"""
Run by .github/workflows/mcp-simplr-deploy.yml: copies this repo's GitHub Secrets/Variables into the
project's Google Secret Manager, so the deployed services can read them. Stdlib only.

Only names listed in a `<name>_agent/backend/.env.example` are copied. The workflow's settings block passes
each one as SETTING_<NAME> (a Secret wins over a Variable with the same name). Values are never printed;
only names are.

Usage:
    python3 scripts/sync_deploy_settings.py                     # in the workflow: copy the settings
    python3 scripts/sync_deploy_settings.py --update-workflow   # after editing an .env.example: rewrite the block

Environment (copying):
    SETTING_<NAME>   one per setting, from the workflow's settings block
    GCP_PROJECT      the Google Cloud project mcp-simplr created for this repo
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from layout.deploy_workflow import (  # noqa: E402  (needs the sys.path line above)
    ENV_PREFIX,
    UPDATE_COMMAND,
    WORKFLOW,
    WorkflowError,
    not_passed,
    setting_names,
    update_workflow,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
# gcloud's message when the secret itself doesn't exist yet.
NOT_FOUND_MARKER = "NOT_FOUND"
MAX_ERROR_CHARS = 500


def collect_values(names: list[str], environ: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Return ({name: value} to copy, [names with no value in GitHub])."""
    values: dict[str, str] = {}
    missing: list[str] = []
    for name in names:
        value = environ.get(ENV_PREFIX + name, "")
        if value:
            values[name] = value
        else:
            missing.append(name)
    return values, missing


class SecretManagerWriter:
    """Adds a new version of a secret, creating the secret on first use. Needs only add/create rights."""

    def __init__(self, project: str, runner=subprocess.run) -> None:
        self.project = project
        self.runner = runner

    def write(self, name: str, value: str) -> str | None:
        """Return None on success, or gcloud's error text (which never contains the value)."""
        added = self._gcloud(["secrets", "versions", "add", name], value)
        if added.returncode == 0:
            return None
        if NOT_FOUND_MARKER not in added.stderr:
            return added.stderr.strip()[:MAX_ERROR_CHARS]
        created = self._gcloud(["secrets", "create", name, "--replication-policy=automatic"], value)
        return None if created.returncode == 0 else created.stderr.strip()[:MAX_ERROR_CHARS]

    def _gcloud(self, args: list[str], value: str) -> subprocess.CompletedProcess:
        # --data-file=- reads the value from stdin, so it never appears in a process list or a log.
        command = ["gcloud", *args, f"--project={self.project}", "--data-file=-", "--quiet"]
        return self.runner(command, input=value, capture_output=True, text=True)


def copy_settings(root: Path) -> int:
    project = os.environ.get("GCP_PROJECT", "")
    if not project:
        print("::error::GCP_PROJECT is not set; see DEPLOY.md")
        return 1
    names = setting_names(root)
    if not names:
        print("No settings listed in any *_agent/backend/.env.example; nothing to copy.")
        return 0
    try:
        unpassed = not_passed(root, names)
    except WorkflowError as error:
        print(f"::error::{error}")
        return 1
    if unpassed:
        print(f"::error::{WORKFLOW.as_posix()} doesn't pass {', '.join(unpassed)} to the deploy. "
              f"Run {UPDATE_COMMAND}, then commit and push.")
        return 1
    values, missing = collect_values(names, dict(os.environ))
    writer = SecretManagerWriter(project)
    failed = []
    for name, value in values.items():
        error = writer.write(name, value)
        if error:
            failed.append(name)
            print(f"::error::Could not copy {name}: {error}")
    copied = [name for name in values if name not in failed]
    print(f"Copied {len(copied)} setting(s): {', '.join(copied) or 'none'}")
    if missing:
        print(f"::warning::Not set in GitHub, so not copied: {', '.join(missing)}. "
              "Settings with a default in config.py use it; a required one stops the service from starting.")
    return 1 if failed else 0


def run_update(root: Path) -> int:
    try:
        changed = update_workflow(root)
    except WorkflowError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    if not (root / WORKFLOW).is_file():
        print(f"No {WORKFLOW.as_posix()} in this repo, so there is nothing to update.")
    elif changed:
        print(f"Updated the settings block in {WORKFLOW.as_posix()}: {', '.join(setting_names(root)) or 'no settings'}.")
    else:
        print(f"{WORKFLOW.as_posix()} already passes every setting.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--update-workflow", action="store_true",
                        help="rewrite the workflow's settings block from every .env.example, then stop")
    args = parser.parse_args(argv)
    if args.update_workflow:
        return run_update(REPO_ROOT)
    return copy_settings(REPO_ROOT)


if __name__ == "__main__":
    sys.exit(main())
