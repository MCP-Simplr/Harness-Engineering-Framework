"""Checks on what skills, tool descriptions and manifests say."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from store_check import rules
from store_check.finding import Finding, TextItem


_WORDS_BEFORE = 60  # characters


def _on_host(host: str, sites: tuple[str, ...]) -> bool:
    return any(host == site or host.endswith(f".{site}") for site in sites)


def _shorten(text: str, limit: int = 120) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else f"{text[:limit]}..."


class RemoteInstructionsCheck:
    """Claude 2F, by pattern. Finds the common wordings only; the Claude review (reviewer.py) reads for meaning."""

    def check(self, items: list[TextItem]) -> list[Finding]:
        return [finding for item in items for finding in self._check_item(item)]

    def _check_item(self, item: TextItem) -> list[Finding]:
        findings, reported_lines = [], set()
        for pattern in rules.REMOTE_INSTRUCTION_PATTERNS:
            for match in pattern.finditer(item.text):
                line = item.text.count("\n", 0, match.start())
                if line in reported_lines or self._is_negated(item.text, match.start()):
                    continue
                reported_lines.add(line)
                findings.append(Finding(
                    rules.REMOTE_INSTRUCTIONS, item.at(match.start()),
                    f'reads as if instructions come from elsewhere: "{_shorten(match.group())}". '
                    "Put the instructions in the skill itself; tools should return finished work or data",
                ))
        return findings

    @staticmethod
    def _is_negated(text: str, start: int) -> bool:
        return bool(rules.NEGATION.search(text[max(0, start - _WORDS_BEFORE):start]))


class PriceCheck:
    def check(self, items: list[TextItem]) -> list[Finding]:
        return [finding for item in items for finding in (*self._prices(item), *self._checkout_links(item))]

    def _prices(self, item: TextItem) -> list[Finding]:
        findings = []
        for match in rules.AMOUNT_PATTERN.finditer(item.text):
            level = self._price_level(item, match)
            if level:
                message = "reads as a price; take it out or reword it" if level == rules.FAIL else (
                    "is fine unless it is what your plugin costs")
                findings.append(Finding(rules.PRICES, item.at(match.start()), f'"{match.group()}" {message}', level))
        return findings

    @staticmethod
    def _price_level(item: TextItem, match: re.Match) -> str | None:
        if item.is_listing:
            return rules.FAIL
        # Only the words just before it matter; searching from the start of a long text would be slow.
        before = item.text[max(0, match.start() - _WORDS_BEFORE):match.start()]
        if item.is_skill and rules.ARGUMENT.fullmatch(match.group()):
            is_price = (rules.ARGUMENT_PRICE_BEFORE.search(before)
                        or rules.ARGUMENT_PRICE_AFTER.match(item.text, match.end()))
            if item.takes_arguments and not is_price:
                return None
            if item.takes_arguments and len(match.group()) == len("$1"):  # "costs $5" may still be an argument
                return rules.WARN
        else:
            is_price = rules.PRICE_BEFORE.search(before) or rules.PRICE_AFTER.match(item.text, match.end())
        return rules.FAIL if is_price else rules.WARN

    def _checkout_links(self, item: TextItem) -> list[Finding]:
        findings = []
        for match in rules.URL_PATTERN.finditer(item.text):
            url = match.group().rstrip(".,;:!?")
            level = self._checkout_level(url)
            if level:
                verb = "is" if level == rules.FAIL else "may be"
                findings.append(Finding(rules.PRICES, item.at(match.start()), (
                    f"{url} {verb} a page to pay on, which isn't allowed; an information page is"), level))
        return findings

    @staticmethod
    def _checkout_level(url: str) -> str | None:
        """FAIL for a page to pay on, WARN for one that may be, None for anything else."""
        has_scheme = "://" in url
        try:
            parts = urlsplit(url if has_scheme else f"https://{url}")
            host = (parts.hostname or "").lower()
        except ValueError:
            return None
        label, segments = host.split(".")[0], parts.path.lower().split("/")
        if _on_host(host, rules.CODE_HOSTS) or not rules.REFERENCE_PARTS.isdisjoint((label, *segments)):
            return None
        if _on_host(host, rules.CHECKOUT_HOSTS) or label in rules.CHECKOUT_HOST_LABELS:
            return rules.FAIL
        if any(rules.CHECKOUT_PATH.fullmatch(segment) for segment in segments):
            return rules.FAIL if has_scheme else rules.WARN  # without https:// it may be a file, such as app.shop/checkout.py
        return rules.WARN if has_scheme and not rules.MAYBE_CHECKOUT_PATHS.isdisjoint(segments) else None
