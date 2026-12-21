"""Checks on what a submission needs around the plugin: pages, prompts, test cases and the reviewers' login."""
from __future__ import annotations

from store_check import rules
from store_check.finding import Finding
from store_check.http_client import HttpClient
from store_check.plugin_files import PluginFiles, as_object

_INTERFACE = 'plugin/plugin.json: extensions["com.openai"].interface'
_TEST_CASES = 'plugin/plugin.json: extensions["com.openai"].review.test_cases'
REVIEW_LOGIN_PATH = "/v1/auth-service/review-login"


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


class ListingCheck:
    def __init__(self, plugin: PluginFiles, http: HttpClient) -> None:
        self.plugin = plugin
        self.http = http

    def check(self) -> list[Finding]:
        return [*self._links(), *self._example_prompts(), *self._test_cases()]

    def _links(self) -> list[Finding]:
        listing = self.plugin.listing
        links = {
            f"{_INTERFACE}.privacyPolicyURL": listing.get("privacyPolicyURL"),
            f"{_INTERFACE}.supportURL": listing.get("supportURL"),
            f"{_INTERFACE}.termsOfServiceURL": listing.get("termsOfServiceURL"),
            "plugin/plugin.json: homepage (your docs)": self.plugin.manifest.get("homepage"),
        }
        problems = ((where, self._link_problem(url)) for where, url in links.items())
        return [Finding(rules.LISTING_LINKS, where, problem) for where, problem in problems if problem]

    def _link_problem(self, url: object) -> str | None:
        if not _is_text(url):
            return "missing"
        if not url.startswith("https://"):
            return f"{url} must start with https://"
        status = self.http.page_status(url)
        if status == 200:
            return None
        return f"{url} can't be reached" if status is None else f"{url} answers {status}, not 200"

    def _example_prompts(self) -> list[Finding]:
        prompts = self.plugin.listing.get("defaultPrompt")
        prompts = prompts if isinstance(prompts, list) else []
        count = len({" ".join(prompt.split()).casefold() for prompt in prompts if _is_text(prompt)})
        if count == len(prompts) == rules.EXAMPLE_PROMPT_COUNT:
            return []
        return [Finding(rules.EXAMPLE_PROMPTS, f"{_INTERFACE}.defaultPrompt",
                        f"needs exactly {rules.EXAMPLE_PROMPT_COUNT} different prompts (found {count})")]

    def _test_cases(self) -> list[Finding]:
        cases = as_object(as_object(self.plugin.openai_settings.get("review")).get("test_cases"))
        findings = []
        for kind, (needed, fields) in rules.TEST_CASE_KINDS.items():
            given = cases.get(kind)
            given = given if isinstance(given, list) else []
            if len(given) != needed:
                findings.append(Finding(
                    rules.TEST_CASES, f"{_TEST_CASES}.{kind}", f"needs exactly {needed} cases (found {len(given)})"))
            for index, case in enumerate(given):
                missing = [field for field in fields if not _is_text(as_object(case).get(field))]
                if missing:
                    findings.append(Finding(
                        rules.TEST_CASES, f"{_TEST_CASES}.{kind}[{index}]", f"missing {', '.join(missing)}"))
        return findings


class ReviewLoginCheck:
    """Asks mcp-simplr whether the project has a store review login."""

    def __init__(self, http: HttpClient, api: str, project_key: str) -> None:
        self.http = http
        self.api = api.rstrip("/")
        self.project_key = project_key.strip()

    def check(self) -> list[Finding]:
        if not self.project_key:
            return [self._finding("not checked: set SIMPLR_PROJECT_KEY to your project key", rules.WARN)]
        status, body = self.http.get_json(f"{self.api}{REVIEW_LOGIN_PATH}", self.project_key)
        exists = as_object(body).get("exists")
        if status == 200 and exists is True:
            return []
        if status == 200 and exists is False:
            return [self._finding('your project has none; create it under "Store review login" on your project page '
                                  "at https://mcp-simplr.au")]
        if status == 401:
            return [self._finding("not checked: mcp-simplr refused SIMPLR_PROJECT_KEY; use your project's current key",
                                  rules.WARN)]
        answer = "didn't answer" if status is None else f"answered {status}"
        return [self._finding(f"not checked: mcp-simplr {answer}; look at your project page instead", rules.WARN)]

    @staticmethod
    def _finding(message: str, level: str | None = None) -> Finding:
        return Finding(rules.REVIEW_LOGIN, "store review login", message, level)
