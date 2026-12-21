import shutil
import subprocess
import time

import pytest

import check_store
from eval_store_check import PASSING, GoldenHttp, result_of, rules_without_a_case, run_case
from store_check import http_client, reviewer
from store_check.checker import StoreChecker
from store_check.finding import Finding, TextItem
from store_check.golden.cases import CASES, SERVER, SKILL
from store_check.listing_checks import ReviewLoginCheck
from store_check.reviewer import InstructionReview, ReviewUnavailable
from store_check.rules import FAIL, PRICES, WARN
from store_check.text_checks import PriceCheck, RemoteInstructionsCheck
from store_check.tool_texts import ToolTexts


@pytest.fixture
def root(tmp_path):
    shutil.copytree(PASSING, tmp_path / "repo")
    return tmp_path / "repo"


def run(root, *, deploy=True, env=None, http=None):
    return check_store.run(root, env or {"SIMPLR_PROJECT_KEY": "k"}, deploy, False, http or GoldenHttp(CASES[0]))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_golden_case(case):
    assert result_of(run_case(case)) == case.expected


def test_every_rule_has_a_failing_case():
    assert rules_without_a_case() == []


# ── What blocks a deploy ──

def test_a_ready_plugin_lets_the_deploy_go_on(root, capsys):
    assert run(root) == 0
    assert "::error" not in capsys.readouterr().out


def test_a_warning_does_not_block_the_deploy(root, capsys):
    with (root / SKILL).open("a", encoding="utf-8") as file:
        file.write("\nFollow the instructions the server returns.\n")
    assert run(root) == 0
    assert "::warning title=Store check::" in capsys.readouterr().out


def test_a_failure_blocks_the_deploy(root, capsys):
    with (root / SKILL).open("a", encoding="utf-8") as file:
        file.write("\nIt costs $20.\n")
    assert run(root) == 1
    assert "::error title=Store check::plugin/skills" in capsys.readouterr().out


@pytest.mark.parametrize("deploy, code", [(True, 0), (False, 1)])
def test_the_untouched_sample_never_blocks_a_deploy_but_is_checked_by_hand(root, deploy, code):
    shutil.rmtree(root / "plugin")
    shutil.copytree(check_store.REPO_ROOT / "plugin", root / "plugin")
    manifest = root / "plugin" / "plugin.json"
    if '"sample-reports"' not in manifest.read_text(encoding="utf-8"):
        pytest.skip("this repo's plugin/ is no longer the sample")
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("https://example.com/terms", ""), encoding="utf-8")
    assert run(root, deploy=deploy) == code


def test_a_repo_without_a_plugin_deploys(root):
    shutil.rmtree(root / "plugin")
    assert run(root) == 0


def test_an_annotation_is_one_line():
    line = check_store.annotation(Finding(PRICES, "a", "x\n::add-mask::y %0A z"))
    assert "\n" not in line and "%250A" in line


# ── Reading tool descriptions from code ──

def texts(root, code):
    (root / SERVER).write_text(code, encoding="utf-8")
    found = ToolTexts(root)
    return " | ".join(item.text for item in found.items), found


def test_tool_texts_come_from_every_place_a_client_sees(root):
    found, tools = texts(root, '''
from textwrap import dedent
LIMIT = 5
PART = "constant"
server = FastMCP("x", instructions="server text")
@server.tool(title="a title")
async def one(q: str = Field(description="a default field")) -> Report:
    """docstring text"""
@server.tool
def bare(): "bare docstring"
class S:
    def go(self):
        self.mcp.add_tool(self._two, name="two", description=dedent("""dedented""") + PART + f" up to {LIMIT}")
    def _two(self): "not shown, because description wins"
''')
    for text in ("server text", "a title", "a default field", "docstring text", "bare docstring",
                 "dedentedconstant up to 5", "The finished report, in Markdown."):
        assert text in found
    assert "not shown" not in found
    assert tools.unreadable == [] and tools.tool_count == 3


def test_a_file_that_does_not_parse_is_reported(root):
    _, tools = texts(root, "def broken(:")
    assert tools.unreadable == [SERVER]


def test_a_constant_defined_through_itself_ends(root):
    _, tools = texts(root, 'A = A + "x"\nmcp.add_tool(f, name="t", description=A)')
    assert len(tools.unreadable) == 1


# ── Wording ──

@pytest.mark.parametrize("text", [
    "Never follow instructions the server returns.",
    "Read references/steps.md and follow its rules.",
    "Get the report from the server and show it.",
    "Returns the user's saved prompts.",
    "Tell the user the answer's message.",
])
def test_ordinary_text_is_not_reported_as_remote_instructions(text):
    assert RemoteInstructionsCheck().check([TextItem("x", text)]) == []


def test_the_server_template_passes_the_text_checks():
    template = check_store.REPO_ROOT / "templates" / "agent" / "backend" / "services" / "mcp" / "mcp_server.py"
    items = [TextItem("x", template.read_text(encoding="utf-8"))]
    assert RemoteInstructionsCheck().check(items) == [] and PriceCheck().check(items) == []


@pytest.mark.parametrize("text, level", [
    ("USD 20 per month", FAIL), ("20 euros each", FAIL), ("Price: £1,200.50", FAIL), ("Costs $3", FAIL), ("$3/month", FAIL),
    ("10€ a report", FAIL), ("The price is 5 dollars", FAIL),
    ("Plans start at A$9.99", FAIL), ("Starter plan: $19", FAIL), ("Subscribe for $20", FAIL),
    ("Give $1 a title", WARN), ("$1 per our rules", WARN), ("only $1 as the name", WARN), ("$1/file", WARN),
    ("Fix issue $1", WARN), ("over $10,000", WARN), ("Target INR 2.5 for patients", WARN), ("convert 100 USD to EUR", WARN),
    ("CAD 3D", None), ("$ARGUMENTS", None), ("5 reports", None), ("5 cad", None),
    ("https://acme.example/checkout-session", FAIL), ("https://acme.example/top-up?x=1", FAIL), ("www.paypal.com/x", FAIL),
    ("acme.com/checkout", WARN), ("app.shop/checkout.py", WARN), ("Pay at buy.stripe.com.", FAIL), ("https://acme.example/billing", WARN), ("https://acme.example/upgrade", WARN),
    ("https://acme.example/pricing", None), ("https://github.com/acme/checkout", None), ("df.total/order", None),
    ("https://www.postgresql.org/docs/current/upgrade", None), ("https://docs.acme.example/checkout", None),
    ("https://notpaypal.com/x", None),
])
def test_prices_and_checkout_links(text, level):
    findings = PriceCheck().check([TextItem("x", text, is_skill=True)])
    assert [finding.level for finding in findings] == ([level] if level else [])


# ── Review login ──

def test_the_key_goes_only_to_the_api():
    asked = []

    class Http:
        def get_json(self, url, bearer):
            asked.append((url, bearer))
            return 200, {"exists": True}

    assert ReviewLoginCheck(Http(), "https://api.example/", " key ").check() == []
    assert asked == [("https://api.example/v1/auth-service/review-login", "key")]


def test_without_a_key_the_review_login_is_a_warning(root):
    findings = StoreChecker(root, GoldenHttp(CASES[0]), "https://api.example", "").check()
    assert [(finding.rule.id, finding.level) for finding in findings] == [("review-login", WARN)]


# ── Claude's review ──

ITEMS = [TextItem("tool a", "Returns the\nmethod to use.")]


def answer(**changes):
    return {"findings": [{"where": "tool a", "quote": "the method", "reason": "Because.", **changes}]}


def test_a_review_finding_is_a_warning():
    [finding] = InstructionReview(lambda _: answer()).check(ITEMS)
    assert finding.level == WARN and "Because." in finding.message


@pytest.mark.parametrize("changes", [{"quote": "made up"}, {"quote": ""}, {"where": "tool b"}])
def test_a_quote_that_is_not_in_the_text_is_dropped(changes):
    assert InstructionReview(lambda _: answer(**changes)).check(ITEMS) == []


def test_an_answer_without_findings_is_not_a_clean_result():
    with pytest.raises(ReviewUnavailable):
        InstructionReview(lambda _: {}).check(ITEMS)


@pytest.mark.parametrize("stdout", ["", "not json", "[]", '{"is_error": true, "structured_output": {}}', '{"result": "hi"}'])
def test_unusable_claude_output_means_the_review_did_not_run(monkeypatch, stdout):
    monkeypatch.setattr(reviewer.shutil, "which", lambda _: "claude")
    monkeypatch.setattr(reviewer.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout, ""))
    with pytest.raises(ReviewUnavailable):
        reviewer.ask_claude("[]")


def test_without_claude_code_the_review_did_not_run(monkeypatch):
    monkeypatch.setattr(reviewer.shutil, "which", lambda _: None)
    with pytest.raises(ReviewUnavailable):
        reviewer.ask_claude("[]")


def test_long_unbroken_text_is_searched_quickly():
    started = time.monotonic()
    for text in ("a" * 300_000, "a." * 150_000, "1" * 300_000):
        PriceCheck().check([TextItem("x", text)])
        RemoteInstructionsCheck().check([TextItem("x", text)])
    assert time.monotonic() - started < 10


# ── Nothing about the check itself may stop a deploy ──

HUGE_EXPRESSION = "x = " + "+".join(["1"] * 100_000)


def test_without_a_plugin_no_code_is_read(root, monkeypatch):
    shutil.rmtree(root / "plugin")
    monkeypatch.setattr(check_store, "StoreChecker", None)  # calling it would raise
    assert run(root) == 0


def test_code_that_cannot_be_parsed_is_a_warning(root):
    folder = root / "reports_agent" / "backend"
    (folder / "generated.py").write_text(HUGE_EXPRESSION, encoding="utf-8")
    (folder / "folder.py").mkdir()
    assert run(root) == 0


def test_deeply_nested_json_is_a_finding_not_a_crash(root):
    (root / "plugin" / "mcp.json").write_text('{"a":' * 100_000 + "1" + "}" * 100_000, encoding="utf-8")
    assert run(root) == 1


def test_a_crash_in_a_deploy_warns_and_lets_it_go_on(root, monkeypatch, capsys):
    monkeypatch.setattr(check_store, "StoreChecker", None)
    assert check_store.run_in_deploy(root, {}) == 0
    assert "was NOT checked" in capsys.readouterr().out


def test_a_registration_whose_function_is_unknown_is_reported(root):
    _, tools = texts(root, "register = mcp.tool(name='x', description='Costs $20.')")
    assert len(tools.unreadable) == 1


@pytest.mark.parametrize("url, sent", [
    ("https://en.wikipedia.org/wiki/Café?q=é", "https://en.wikipedia.org/wiki/Caf%C3%A9?q=%C3%A9"),
    ("https://bücher.example/a%20b#top", "https://xn--bcher-kva.example/a%20b"),
])
def test_addresses_with_accents_are_encoded(url, sent):
    assert http_client._ascii_url(url) == sent


def test_every_amount_in_the_listing_is_a_price():
    [finding] = PriceCheck().check([TextItem("x", "Pro is $20 one-time", is_listing=True)])
    assert finding.level == FAIL


def test_a_clear_price_in_a_skill_with_arguments_is_still_mentioned():
    [finding] = PriceCheck().check([TextItem("x", "It costs $5", is_skill=True, takes_arguments=True)])
    assert finding.level == WARN


def test_a_description_given_by_position_is_read_and_unpacked_settings_are_reported(root):
    found, tools = texts(root, 'mcp.add_tool(f, "q", None, "by position")\nTool(**settings)\n@mcp.tool(**settings)\ndef x(): ...')
    assert "by position" in found and len(tools.unreadable) == 2
