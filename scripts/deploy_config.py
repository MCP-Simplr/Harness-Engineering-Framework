#!/usr/bin/env python3
"""
Run by .github/workflows/mcp-simplr-deploy.yml, first: finds the Google Cloud project this repo deploys to,
so you never copy those values into GitHub. Stdlib only.

It asks mcp-simplr (POST /v1/deploy/config) with this run's GitHub OIDC token, which proves which repo and
branch the workflow runs for; mcp-simplr only answers for that repo. If the three MCP_SIMPLR_* GitHub
Variables from an older setup are all set, they win and nothing is asked.

Writes step outputs `ready` ("true"/"false"), `gcp_project`, `workload_identity_provider` and
`service_account`. When the repo isn't connected yet it prints a notice saying what to do and ends without
failing; the later steps then don't run. A refused or unreachable request fails the step.

Environment (set by GitHub or the workflow):
    MCP_SIMPLR_API                          e.g. https://api.mcp-simplr.au
    VAR_GCP_PROJECT, VAR_WORKLOAD_IDENTITY_PROVIDER, VAR_SERVICE_ACCOUNT   the optional GitHub Variables
    ACTIONS_ID_TOKEN_REQUEST_URL, ACTIONS_ID_TOKEN_REQUEST_TOKEN            GitHub's OIDC token service
    GITHUB_OUTPUT                           where step outputs go
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

FIELDS = ("gcp_project", "workload_identity_provider", "service_account")
VARIABLES = {
    "gcp_project": "VAR_GCP_PROJECT",
    "workload_identity_provider": "VAR_WORKLOAD_IDENTITY_PROVIDER",
    "service_account": "VAR_SERVICE_ACCOUNT",
}
# Project ids, provider paths and service-account emails only use these; anything else (a newline in
# particular, which could add a step output) is refused.
VALUE_PATTERN = re.compile(r"[A-Za-z0-9@._/-]{1,300}")
TIMEOUT_SECONDS = 30
MAX_MESSAGE_CHARS = 500
CONTACT = "Questions: contact@mcp-simplr.au"

# (method, url, headers, body) -> (status, parsed JSON or None)
Fetch = Callable[..., tuple]


class ConfigError(Exception):
    """The step should fail with this message."""


def http_json(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, dict | None]:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ConfigError(f"Couldn't reach {urllib.parse.urlsplit(url).netloc}: {exc}") from exc
    try:
        parsed = json.loads(raw or b"null")
    except ValueError:
        parsed = None
    return status, parsed if isinstance(parsed, dict) else None


def one_line(text: object) -> str:
    """Single line, so it can't start another workflow command."""
    return " ".join(str(text).split())[:MAX_MESSAGE_CHARS]


def checked(values: dict, source: str) -> dict[str, str]:
    for field in FIELDS:
        value = values.get(field)
        if not isinstance(value, str) or not VALUE_PATTERN.fullmatch(value):
            raise ConfigError(f"{source} has an unexpected {field}. {CONTACT}")
    return {field: values[field] for field in FIELDS}


def from_variables(env: dict) -> dict[str, str] | None:
    """The three GitHub Variables, if all are set (an older setup); otherwise None."""
    values = {field: env.get(name, "").strip() for field, name in VARIABLES.items()}
    return values if all(values.values()) else None


def oidc_token(env: dict, fetch: Fetch) -> str:
    """A GitHub OIDC token addressed to mcp-simplr (needs `id-token: write`)."""
    url, bearer = env.get("ACTIONS_ID_TOKEN_REQUEST_URL"), env.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if not url or not bearer:
        raise ConfigError("GitHub gave this run no identity token; the workflow needs `id-token: write`.")
    audience = urllib.parse.quote(env["MCP_SIMPLR_API"], safe="")
    status, body = fetch("GET", f"{url}&audience={audience}", {"Authorization": f"bearer {bearer}"}, None)
    token = (body or {}).get("value")
    if status != 200 or not isinstance(token, str) or not token:
        raise ConfigError(f"GitHub didn't issue an identity token (HTTP {status}).")
    print(f"::add-mask::{token}")
    return token


def from_mcp_simplr(env: dict, fetch: Fetch) -> tuple[dict[str, str] | None, str]:
    """(values, "") when the repo is connected, else (None, what to do next)."""
    token = oidc_token(env, fetch)
    status, body = fetch(
        "POST", f"{env['MCP_SIMPLR_API']}/v1/deploy/config",
        {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, b"{}",
    )
    body = body or {}
    if status != 200:
        reason = one_line(body.get("detail") or "no reason given")
        raise ConfigError(f"mcp-simplr didn't answer (HTTP {status}): {reason}. {CONTACT}")
    if body.get("ready") is True:
        return checked(body, "mcp-simplr's answer"), ""
    return None, one_line(body.get("message") or "This repo isn't connected yet; ask your coding agent to connect it.")


def write_outputs(path: str, ready: bool, values: dict[str, str] | None) -> None:
    lines = [f"ready={'true' if ready else 'false'}"]
    lines += [f"{field}={(values or {}).get(field, '')}" for field in FIELDS]
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def run(env: dict, fetch: Fetch = http_json) -> int:
    try:
        values = from_variables(env)
        if values is not None:
            values = checked(values, "A MCP_SIMPLR_* GitHub Variable")
            print("Using the MCP_SIMPLR_* GitHub Variables (they win over asking mcp-simplr).")
        else:
            values, notice = from_mcp_simplr(env, fetch)
            if values is None:
                print(f"::notice title=Not deployed::{notice}")
                write_outputs(env["GITHUB_OUTPUT"], False, None)
                return 0
        print(f"Google Cloud project: {values['gcp_project']}")
        write_outputs(env["GITHUB_OUTPUT"], True, values)
        return 0
    except ConfigError as exc:
        print(f"::error::{one_line(exc)}")
        return 1


if __name__ == "__main__":
    sys.exit(run(dict(os.environ)))
