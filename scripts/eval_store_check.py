#!/usr/bin/env python3
"""
Measures the store check on its golden set (`just eval-store-check`): one plugin that must pass, and one broken copy per
case that must report exactly the broken rule. No network: pages and mcp-simplr's answers are stand-ins.

With --review it also asks Claude Code about each review case (uses your Claude plan) and counts right answers. Run that
after changing store_check/reviewer_prompt.md.

Exit codes: 0 every case came out as expected, 1 something didn't (or the review couldn't run).
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from store_check.checker import StoreChecker  # noqa: E402  (needs the sys.path line above)
from store_check.finding import Finding, TextItem  # noqa: E402
from store_check.golden.cases import CASES, REVIEW_CASES, Case  # noqa: E402
from store_check.reviewer import InstructionReview, ReviewUnavailable  # noqa: E402
from store_check.rules import ALL_RULES  # noqa: E402

PASSING = Path(__file__).resolve().parent / "store_check" / "golden" / "passing"


class GoldenHttp:
    """Stands in for HttpClient with the case's answers."""

    def __init__(self, case: Case) -> None:
        self.case = case

    def page_status(self, url: str) -> int | None:
        return self.case.page_statuses.get(url, 200)

    def get_json(self, _url: str, _bearer: str) -> tuple[int | None, object]:
        return self.case.login_answer


def run_case(case: Case) -> list[Finding]:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "repo"
        shutil.copytree(PASSING, root)
        case.change(root)
        return StoreChecker(root, GoldenHttp(case), "https://api.example", "golden-key").check()


def result_of(findings: list[Finding]) -> frozenset[tuple[str, str]]:
    return frozenset((finding.rule.id, finding.level) for finding in findings)


def rules_without_a_case() -> list[str]:
    covered = {rule_id for case in CASES for rule_id, _level in case.expected}
    return [rule.id for rule in ALL_RULES if rule.id not in covered]


def eval_rules() -> bool:
    right = 0
    for case in CASES:
        findings = run_case(case)
        is_right = result_of(findings) == case.expected
        right += is_right
        print(f"{'ok   ' if is_right else 'WRONG'} {case.name}")
        if not is_right:
            print(f"        expected {sorted(case.expected)}")
            for finding in findings:
                print(f"        got {finding.level} {finding.rule.id}: {finding.where}: {finding.message}")
    uncovered = rules_without_a_case()
    print(f"\nRules: {right} of {len(CASES)} cases right.")
    if uncovered:
        print(f"No failing case for: {', '.join(uncovered)}")
    return right == len(CASES) and not uncovered


def eval_review() -> bool:
    """All review cases in one question, the way a real plugin's texts are sent."""
    items = [TextItem(f"text {number}", case.text) for number, case in enumerate(REVIEW_CASES, start=1)]
    try:
        reported = {finding.where for finding in InstructionReview().check(items)}
    except ReviewUnavailable as error:
        print(f"\nClaude's review: not run, {error}.")
        return False
    right = 0
    print()
    for item, case in zip(items, REVIEW_CASES):
        is_right = (item.where in reported) == case.breaks_rule
        right += is_right
        print(f"{'ok   ' if is_right else 'WRONG'} {case.name} ({'breaks' if case.breaks_rule else 'keeps'} the rule)")
    print(f"\nClaude's review: {right} of {len(REVIEW_CASES)} cases right.")
    return right == len(REVIEW_CASES)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--review", action="store_true", help="also measure Claude's review")
    args = parser.parse_args()
    passed = eval_rules()
    if args.review:
        passed = eval_review() and passed
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
