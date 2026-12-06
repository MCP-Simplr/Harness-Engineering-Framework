#!/usr/bin/env python3
"""
Run by .github/workflows/mcp-simplr-deploy.yml: copies this repo's GitHub Secrets/Variables into the
project's Google Secret Manager, so the deployed services can read them. Stdlib only.

Only names listed in a `<name>_agent/backend/.env.example` are copied. A Secret wins over a Variable with
the same name. Values are never printed; only names are.

Environment:
    GITHUB_SECRETS_JSON   ${{ toJSON(secrets) }}
    GITHUB_VARS_JSON      ${{ toJSON(vars) }}
    GCP_PROJECT           the Google Cloud project mcp-simplr created for this repo
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from layout.env_file import read_env_keys  # noqa: E402  (needs the sys.path line above)

REPO_ROOT = Path(__file__).resolve().parent.parent
# GitHub adds its own token to `secrets`; it is never a service setting. The mcp-simplr deploy sets
# MCP_SIMPLR_PUBLIC_URL on the service itself, so a Secret must never stand in for it.
EXCLUDED_NAMES = {"GITHUB_TOKEN", "MCP_SIMPLR_PUBLIC_URL"}
# gcloud's message when the secret itself doesn't exist yet.
NOT_FOUND_MARKER = "NOT_FOUND"
MAX_ERROR_CHARS = 500


def setting_names(root: Path) -> list[str]:
    """Every setting name listed in any <name>_agent/backend/.env.example."""
    names: set[str] = set()
    for env_file in sorted(root.glob("*_agent/backend/.env.example")):
        keys, _ = read_env_keys(env_file)  # malformed lines are the layout check's job, not this one's
        names.update(keys)
    return sorted(names - EXCLUDED_NAMES)


def collect_values(names: list[str], secrets: dict, variables: dict) -> tuple[dict[str, str], list[str]]:
    """Return ({name: value} to copy, [names with no value in GitHub])."""
    secrets = {str(key).upper(): value for key, value in secrets.items()}
    variables = {str(key).upper(): value for key, value in variables.items()}
    values: dict[str, str] = {}
    missing: list[str] = []
    for name in names:
        value = secrets.get(name) or variables.get(name)
        if isinstance(value, str) and value:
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


def load_json_env(name: str) -> dict:
    try:
        loaded = json.loads(os.environ.get(name) or "{}")
    except json.JSONDecodeError:
        raise SystemExit(f"{name} is not valid JSON")  # don't echo it: it holds secret values
    return loaded if isinstance(loaded, dict) else {}


def main() -> int:
    project = os.environ.get("GCP_PROJECT", "")
    if not project:
        print("::error::GCP_PROJECT is not set; see DEPLOY.md")
        return 1
    names = setting_names(REPO_ROOT)
    if not names:
        print("No settings listed in any *_agent/backend/.env.example; nothing to copy.")
        return 0
    values, missing = collect_values(names, load_json_env("GITHUB_SECRETS_JSON"), load_json_env("GITHUB_VARS_JSON"))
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


if __name__ == "__main__":
    sys.exit(main())
