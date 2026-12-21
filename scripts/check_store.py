#!/usr/bin/env python3
"""
Checks your plugin against the Claude and ChatGPT/Codex store rules before you submit it (`just check-store`).

It reads plugin/, the packages built from it and your MCP tools' descriptions, opens your public pages, and asks
mcp-simplr whether your project has a store review login. If Claude Code is installed, Claude also reads the texts.
The rules, their sources and the day they were read are in scripts/store_check/rules.py.

Usage:
    python scripts/check_store.py               # everything
    python scripts/check_store.py --no-review   # without Claude reading the texts
    python scripts/check_store.py --deploy      # in the deploy workflow: GitHub annotations, no Claude review

Environment: SIMPLR_PROJECT_KEY (for the review login check), MCP_SIMPLR_API (default https://api.mcp-simplr.au).
Stdlib only. Exit codes: 0 nothing blocks a submission (there may be warnings), 1 something does.
"""
from __future__ import annotations

import argparse
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from store_check.checker import StoreChecker  # noqa: E402  (needs the sys.path line above)
from store_check.finding import Finding  # noqa: E402
from store_check.http_client import HttpClient  # noqa: E402
from store_check.plugin_files import PluginFiles  # noqa: E402
from store_check.reviewer import InstructionReview, ReviewUnavailable  # noqa: E402
from store_check.rules import READ_ON  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_API = "https://api.mcp-simplr.au"
SAMPLE_NAME = "sample-reports"  # the template's own plugin, which nobody submits


def not_started(root: Path) -> str | None:
    """Why a deploy has no plugin to check, or None. Most repos never publish one, and must still deploy."""
    if not (root / "plugin").is_dir():
        return "This repo has no plugin/ folder"
    if PluginFiles(root / "plugin").manifest.get("name") == SAMPLE_NAME:
        return "plugin/ is still the template's sample"
    return None


def review(checker: StoreChecker) -> tuple[list[Finding], str]:
    """Claude's findings and one line saying whether the review ran."""
    print("Claude is reading the skill and tool texts...", flush=True)
    try:
        return InstructionReview().check(checker.instruction_texts), "Claude's review: done."
    except ReviewUnavailable as error:
        return [], f"Claude's review: not done, {error}. Only the pattern list was used for rule 2F."


def annotation(finding: Finding) -> str:
    """A GitHub Actions error or warning. One line, so text from the plugin can't start another command."""
    text = " ".join(f"{finding.where}: {finding.message} [{finding.rule.title}] {finding.rule.sources[0]}".split())
    return f"::{'error' if finding.blocks else 'warning'} title=Store check::{text.replace('%', '%25')}"


def print_report(findings: list[Finding]) -> None:
    """Grouped by rule, so each rule and its source is shown once."""
    for rule in dict.fromkeys(finding.rule for finding in findings):
        print(f"\n{rule.title}")
        for source in rule.sources:
            print(f"  {source}")
        for finding in findings:
            if finding.rule == rule:
                print(f"  {'FAIL' if finding.blocks else 'warn'}  {finding.where}: {finding.message}")


def run(root: Path, env: dict, deploy: bool, with_review: bool, http: HttpClient | None = None) -> int:
    reason = not_started(root) if deploy else None
    if reason:
        print(f"{reason}, so there is no plugin to check for the stores.")
        return 0
    api, project_key = env.get("MCP_SIMPLR_API") or DEFAULT_API, env.get("SIMPLR_PROJECT_KEY", "")
    checker = StoreChecker(root, http or HttpClient(), api, project_key)
    findings, review_note = checker.check(), "Claude's review: not run."
    if with_review and not deploy:
        reviewed, review_note = review(checker)
        findings += reviewed
    if deploy:
        for finding in findings:
            print(annotation(finding))
    else:
        print_report(findings)
    failures = sum(finding.blocks for finding in findings)
    print(f"\n{failures} to fix, {len(findings) - failures} to look at. Store rules read on {READ_ON}. {review_note}")
    return 1 if failures else 0


def run_in_deploy(root: Path, env: dict) -> int:
    """A bug in this check must not stop someone's server from deploying, so a crash is only a (visible) warning."""
    try:
        return run(root, env, deploy=True, with_review=False)
    except Exception:  # noqa: BLE001 - see above
        traceback.print_exc()
        print("::warning title=Store check::The store check itself failed, so your plugin was NOT checked. The error is in "
              "this step's log; please send it to contact@mcp-simplr.au.")
        return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--deploy", action="store_true", help="run as a step of the deploy workflow")
    parser.add_argument("--no-review", action="store_true", help="don't ask Claude to read the texts")
    args = parser.parse_args()
    if args.deploy:
        return run_in_deploy(REPO_ROOT, dict(os.environ))
    return run(REPO_ROOT, dict(os.environ), deploy=False, with_review=not args.no_review)


if __name__ == "__main__":
    sys.exit(main())
