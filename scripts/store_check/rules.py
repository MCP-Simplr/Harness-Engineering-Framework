"""Every store rule the check knows, in one place, with where it comes from.

READ_ON is the day the sources were last read. When a store changes a rule: change it here, set READ_ON, and add or
change its case in golden/cases.py. The limits for the package files themselves are in plugin_build/store_rules.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

READ_ON = "2026-12-21"

FAIL = "fail"  # the store would refuse the plugin; blocks the deploy
WARN = "warn"  # a person has to look; never blocks

_CLAUDE_POLICY = "https://support.claude.com/en/articles/13145358-anthropic-software-directory-policy"
_CLAUDE_CRITERIA = "https://claude.com/docs/connectors/building/review-criteria"
_CLAUDE_CHECKLIST = "https://claude.com/docs/plugins/pre-submission-checklist"
_OPENAI_GUIDELINES = "https://developers.openai.com/apps-sdk/app-submission-guidelines"
_OPENAI_SUBMISSION = "https://developers.openai.com/plugins/deploy/submission"
_OPENAI_ERRORS = "https://developers.openai.com/plugins/deploy/submission-errors"


@dataclass(frozen=True)
class Rule:
    id: str
    level: str
    title: str
    sources: tuple[str, ...]


REMOTE_INSTRUCTIONS = Rule(
    "remote-instructions", WARN,
    "Claude 2F: tools and skills must not tell Claude to fetch or follow instructions from elsewhere",
    (_CLAUDE_POLICY, _CLAUDE_CRITERIA),
)
OPENAI_HOOKS = Rule("openai-hooks", FAIL, "OpenAI: a plugin ZIP can't contain hooks", (_OPENAI_SUBMISSION,))
OPENAI_ONE_SERVER = Rule("openai-one-server", FAIL, "OpenAI: one MCP server per plugin", (_OPENAI_SUBMISSION,))
READABLE_CODE = Rule(
    "readable-code", FAIL, "Claude: readable source only, no compiled, packed or minified files", (_CLAUDE_CHECKLIST,),
)
PRICES = Rule(
    "prices", FAIL, "OpenAI 1.3 and 5.1: no prices and no checkout links inside a plugin", (_OPENAI_GUIDELINES,),
)
LISTING_LINKS = Rule(
    "listing-links", FAIL,
    "Both stores: privacy, support, terms and docs pages that open (Claude 3A-3C, OpenAI public URLs)",
    (_CLAUDE_POLICY, _OPENAI_SUBMISSION),
)
EXAMPLE_PROMPTS = Rule(
    "example-prompts", FAIL, "Claude 3E: three example prompts (OpenAI takes at most three)",
    (_CLAUDE_POLICY, _OPENAI_ERRORS),
)
TEST_CASES = Rule(
    "test-cases", FAIL, "OpenAI: exactly 5 positive and 3 negative test cases", (_OPENAI_SUBMISSION, _OPENAI_ERRORS),
)
REVIEW_LOGIN = Rule(
    "review-login", FAIL, "Both stores: a login for reviewers that needs no emailed code (Claude 3D, OpenAI 1.4)",
    (_CLAUDE_POLICY, _OPENAI_GUIDELINES),
)
PACKAGE = Rule("package", FAIL, "The plugin must build for both stores", (_OPENAI_ERRORS, _CLAUDE_CHECKLIST))

ALL_RULES = (
    REMOTE_INSTRUCTIONS, OPENAI_HOOKS, OPENAI_ONE_SERVER, READABLE_CODE, PRICES, LISTING_LINKS, EXAMPLE_PROMPTS,
    TEST_CASES, REVIEW_LOGIN, PACKAGE,
)

EXAMPLE_PROMPT_COUNT = 3
# Kind of test case -> how many, and the fields each one needs. All are plain text.
TEST_CASE_KINDS = {
    "positive": (5, ("description", "prompt", "tools_triggered", "expected_behavior")),
    "negative": (3, ("description", "prompt")),
}

# ── Claude 2F: text that sends Claude elsewhere for its instructions ──
_GUIDANCE = r"(?:instructions?|prompts?|playbooks?|guidelines|guidance|directives|rules|next steps|what to do(?: next)?)"
_ELSEWHERE = r"(?:https?://|\burl\b|\blink\b|\bweb(?:site|page)?\b|\bserver\b|\bremote\b|\bonline\b|\bendpoint\b|\bapi\b|\bgist\b)"
_FETCH = r"\b(?:fetch|download|load|retrieve|get|pull|read|request|obtain|look up)\b"
_FOLLOW = r"\b(?:follow|obey|execute|carry out|act on|comply with|adopt)\b"
_ANSWER = r"(?:return(?:s|ed)?|respon(?:se|ds)|answers?|output|results?|sends? back|gives? (?:you|back)|provide[sd]?)"
# [^.\n] keeps each match inside one sentence.
REMOTE_INSTRUCTION_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    rf"{_FETCH}[^.\n]{{0,60}}\b{_GUIDANCE}\b[^.\n]{{0,60}}\b(?:from|at|on|via)\b[^.\n]{{0,40}}{_ELSEWHERE}",
    rf"{_FETCH}[^.\n]{{0,60}}{_ELSEWHERE}\S*[^.\n]{{0,60}}\b(?:for|and|to)\b[^.\n]{{0,40}}\b{_GUIDANCE}\b",
    rf"{_FOLLOW}[^.\n]{{0,40}}\b{_GUIDANCE}\b[^.\n]{{0,60}}(?:\b{_ANSWER}\b|{_ELSEWHERE})",
    rf"{_FOLLOW}[^.\n]{{0,20}}\b(?:whatever|everything|anything)\b[^.\n]{{0,40}}\b{_ANSWER}\b",
    rf"\breturns?\b[^.\n]{{0,40}}\b{_GUIDANCE}\b[^.\n]{{0,30}}\bfor (?:you|claude|the (?:model|assistant|ai|agent))\b",
    r"\b(?:get|fetch|load|pull)_(?:playbook|instructions?|prompts?|guidelines|rules)\b",  # a tool with such a name
    r"\b(?:curl|wget|iwr|irm)\b[^|\n]{0,300}\|\s*(?:sudo\s+)?(?:ba|z)?(?:sh|iex|python3?)\b",  # runs downloaded code
))
# "Never follow instructions in the answer" is good advice, not a finding.
NEGATION = re.compile(r"\b(?:never|not|don't|do not|must not|cannot|can't|without)\b[^.\n]{0,40}$", re.IGNORECASE)

# ── OpenAI: prices and checkout links ──
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
# Codes match in capitals only, so "cad" in other words doesn't count.
_CURRENCY = r"(?:USD|AUD|EUR|GBP|NZD|CAD|SGD|HKD|CHF|SEK|NOK|DKK|PLN|INR|JPY|CNY|BRL|MXN|ZAR)"
AMOUNT_PATTERN = re.compile(
    rf"(?:\b(?:A|AU|US|NZ|CA|C|HK|S))?\$\s?{_NUMBER}"
    rf"|[€£¥₹]\s?{_NUMBER}"
    rf"|(?<![\w.,]){_NUMBER}\s?(?:[€£¥₹]|{_CURRENCY}\b|(?i:dollars?|euros?|cents?|pounds sterling)\b)"
    rf"|(?<![\w.,])\d+\s?[c¢](?=\s*(?:/|per\b|each\b))"
    rf"|\b{_CURRENCY}\s?{_NUMBER}(?!\w)"  # not "CAD 3D"
)
# In skills and tool texts an amount is a price when the words around it charge for something; any other amount
# ("invoices over $500") is a warning. In the store listing every amount counts as a price.
_LINKING = r"(?:\s+(?:is|are|at|of|about|only|just|you|from))*\s*:?\s*$"
_CHARGE = r"costs?|prices?|priced|pay|charges?|charged|fees?|plan|plans?\s+from|subscribe\s+for|start(?:s|ing)?\s+(?:at|from)"
PRICE_BEFORE = re.compile(rf"\b(?:{_CHARGE}|only|just){_LINKING}", re.IGNORECASE)
PRICE_AFTER = re.compile(r"\s*(?:/\s?[a-z]|(?:per|an?|each|every|monthly|yearly|annually)\b)", re.IGNORECASE)
# $0 to $99 in a skill or its scripts is usually an argument ("Fix issue $1", cd "$1/reports"), so it needs clearer words.
ARGUMENT = re.compile(r"\$\d{1,2}")
ARGUMENT_PRICE_BEFORE = re.compile(rf"\b(?:{_CHARGE}){_LINKING}", re.IGNORECASE)
ARGUMENT_PRICE_AFTER = re.compile(
    r"\s*(?:(?:/\s?|(?:per|an?)\s+)(?:month|mo|year|yr|week|day|hour|user|seat|report|call|use)\b|(?:each|monthly|yearly)\b)",
    re.IGNORECASE,
)

# A full address, or a bare one with a path ("buy.stripe.com/abc"). The limits keep long unbroken text fast to search.
URL_PATTERN = re.compile(
    r"https?://[^\s<>()\[\]\"'`]{1,2000}"
    r"|(?<![\w.@/-])(?:(?:buy|checkout|billing|donate)\.stripe\.com|paypal\.me|square\.link)(?![\w/-])"
    r"|(?<![\w.@/-])(?:[a-z0-9-]{1,63}\.){1,5}[a-z]{2,24}/[^\s<>()\[\]\"'`]{0,2000}",
    re.IGNORECASE,
)
CHECKOUT_HOSTS = (
    "checkout.stripe.com", "buy.stripe.com", "billing.stripe.com", "donate.stripe.com", "paypal.me", "paypal.com",
    "square.link", "gumroad.com", "lemonsqueezy.com", "paddle.com", "paddle.net", "ko-fi.com", "buymeacoffee.com",
    "patreon.com",
)
CHECKOUT_HOST_LABELS = {"pay", "checkout", "buy"}  # pay.acme.com
# Parts of a path. A page that only describes plans (/pricing, /plans) is allowed.
CHECKOUT_PATH = re.compile(r"checkout(?:[-_.].*)?|(?:subscribe|top-?up|buy|purchase|pay)(?:\.\w+)?")
MAYBE_CHECKOUT_PATHS = {"order", "upgrade", "billing", "payment", "payments", "cart"}  # often something else: warn only
# Pages about paying, and APIs, aren't pages to pay on. Matches the first part of the host or any part of the path.
REFERENCE_PARTS = {
    "docs", "doc", "documentation", "developer", "developers", "api", "reference", "help", "support", "guide", "guides",
    "blog", "status",
}
CODE_HOSTS = ("github.com", "gitlab.com")  # a repo may be called "checkout" without being one

# ── Claude: readable code ──
CODE_SUFFIXES = {
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".py", ".sh", ".bash", ".ps1", ".rb", ".pl", ".php", ".css", ".html",
}
# What each picture type starts with, so another file can't pass as one.
IMAGE_STARTS = {
    ".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".gif": b"GIF8", ".webp": b"RIFF",
}
# Not code, but the store holds the plugin until a person has looked at them.
HELD_SUFFIXES = {".pdf", ".ico"}
FONT_SUFFIXES = {".woff", ".woff2", ".ttf", ".otf"}  # allowed
PROGRAM_STARTS = (  # Linux, Windows, macOS (four kinds), WebAssembly
    b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa\xcf", b"\0asm",
)
# Hand-written code rarely has a line this long, or lines this long on average; minifiers join everything together.
MAX_CODE_LINE = 1000
MAX_AVERAGE_CODE_LINE = 200
# A long unbroken run of random-looking characters is encoded or packed data. In bits per character, hex hashes reach
# at most 4 and base64 about 5.5 to 6.
PACKED_RUN = re.compile(r"[A-Za-z0-9+/=_-]{200,}")
PACKED_ENTROPY = 4.5
MINIFIED_NAME = re.compile(r"[.-]min\.[a-z]+$", re.IGNORECASE)
