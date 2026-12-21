import asyncio
import json
import logging

import httpx
import pytest

import services.mcp.simplr_charge as simplr_charge
from constants import MCP_SIMPLR_API_BASE, MCP_SIMPLR_CHARGE_PATH, MCP_SIMPLR_CHARGE_RETRY_DELAYS_SECONDS
from models.charge import ChargeStatus
from services.mcp.simplr_charge import SimplrCharge

INFO_URL = "https://mcp-simplr.au/p/reports"
TOPUP_URL = "https://mcp-simplr.au/topup?project=1"
MOST_TRIES = len(MCP_SIMPLR_CHARGE_RETRY_DELAYS_SECONDS) + 1
IN_PROGRESS = httpx.Response(409, json={"error": "charge_in_progress", "detail": "raw"})
UNCONFIRMED = httpx.Response(502, json={"error": "charge_unconfirmed", "detail": "raw"})
LOST = httpx.ReadTimeout("lost")


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    monkeypatch.setattr(simplr_charge, "MCP_SIMPLR_CHARGE_RETRY_DELAYS_SECONDS", (0,) * (MOST_TRIES - 1))


def charge_with(*answers):
    """Charge once against these answers in turn (the last one repeats); returns the result and the requests sent."""
    requests = []

    def handler(request):
        requests.append(request)
        answer = answers[min(len(requests), len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    charger = SimplrCharge(transport=httpx.MockTransport(handler))
    return asyncio.run(charger.charge("user-token", quantity=3, description="Report")), requests


def test_sends_the_project_key_the_user_token_and_the_quantity():
    result, [request] = charge_with(httpx.Response(200, json={"amount_cents": 500}))

    assert str(request.url) == MCP_SIMPLR_API_BASE + MCP_SIMPLR_CHARGE_PATH
    assert request.method == "POST"
    assert request.headers["authorization"] == "Bearer simplr_owner_test_dummy"
    assert request.headers["x-simplr-user-token"] == "user-token"
    assert json.loads(request.content) == {"quantity": 3, "description": "Report"}
    assert 1 <= len(request.headers["idempotency-key"]) <= 64
    assert result.status is ChargeStatus.PAID


def test_a_200_is_paid_whatever_the_body_holds():
    assert charge_with(httpx.Response(200, text="not json"))[0].status is ChargeStatus.PAID


@pytest.mark.parametrize(("body", "link"), [
    ({"detail": "raw", "topup_url": TOPUP_URL}, TOPUP_URL),
    ({"detail": "raw", "info_url": INFO_URL}, INFO_URL),
    ({"detail": "raw", "info_url": INFO_URL, "topup_url": TOPUP_URL}, INFO_URL),
])
def test_a_402_shows_the_customer_mcp_simplrs_link(body, link):
    result, _ = charge_with(httpx.Response(402, json=body))

    assert result.status is ChargeStatus.NEEDS_FUNDS
    assert result.link == link
    assert "raw" not in result.message


@pytest.mark.parametrize("body", [
    {"detail": "Your card was declined."},
    {"topup_url": "https://evil.example/topup"},
    {"topup_url": "http://mcp-simplr.au/topup"},
    {"topup_url": "https://mcp-simplr.au.evil.example/topup"},
    {"topup_url": "https://mcp-simplr.au@evil.example/topup"},
    {"topup_url": "https://[broken"},
    {"topup_url": 7},
    # A bad info_url must never fall back to the checkout link OpenAI forbids.
    {"info_url": None, "topup_url": TOPUP_URL},
])
def test_any_other_402_has_no_link(body):
    result, _ = charge_with(httpx.Response(402, json=body))

    assert result.status is ChargeStatus.NOT_CHARGED
    assert result.link is None


@pytest.mark.parametrize("first", [LOST, IN_PROGRESS, UNCONFIRMED, httpx.Response(500), httpx.Response(504, text="<html>")])
def test_a_retry_reuses_the_same_key(first):
    result, requests = charge_with(first, httpx.Response(200, json={}))

    assert result.status is ChargeStatus.PAID
    assert len(requests) == 2
    assert requests[0].headers["idempotency-key"] == requests[1].headers["idempotency-key"]
    assert requests[0].content == requests[1].content


def test_each_purchase_gets_its_own_key():
    paid = httpx.Response(200, json={})
    keys = {charge_with(paid)[1][0].headers["idempotency-key"] for _ in range(2)}

    assert len(keys) == 2


@pytest.mark.parametrize("answer", [
    LOST, IN_PROGRESS, UNCONFIRMED, httpx.Response(500), httpx.Response(503, text="<html>"),
    # Not in mcp-simplr's contract, so from something in between: the charge may have gone through.
    *[httpx.Response(status) for status in (201, 302, 404, 408, 499, 505, 520, 524, 529)],
])
def test_gives_up_as_unconfirmed_when_the_customer_may_have_been_charged(answer):
    result, requests = charge_with(answer)

    assert result.status is ChargeStatus.UNCONFIRMED
    assert len(requests) == MOST_TRIES


@pytest.mark.parametrize("answer", [
    httpx.ConnectError("no route"),
    httpx.Response(502, json={"detail": "Payment provider error."}),
    httpx.Response(503, json={"detail": "The service provider has not completed Stripe onboarding."}),
])
def test_gives_up_as_not_charged_when_nothing_can_have_been_charged(answer):
    result, requests = charge_with(answer)

    assert result.status is ChargeStatus.NOT_CHARGED
    assert len(requests) == MOST_TRIES


def test_a_402_settles_an_earlier_lost_answer():
    assert charge_with(LOST, httpx.Response(402, json={"topup_url": TOPUP_URL}))[0].status is ChargeStatus.NEEDS_FUNDS


def test_any_other_refusal_leaves_an_earlier_lost_answer_unconfirmed():
    assert charge_with(LOST, httpx.Response(401, json={}))[0].status is ChargeStatus.UNCONFIRMED


@pytest.mark.parametrize(("status", "body", "words"), [
    (429, {"detail": "Daily spending limit reached: 100.00 AUD"}, "limit"),
    (429, {"error": "plan_limit_reached"}, "limit"),
    (403, {"error": "not_subscribed"}, "sign in again"),
    (403, {"detail": "This customer has disconnected this service and can no longer be charged."}, "sign in again"),
    (403, {"detail": "This service has been suspended by MCP-Simplr."}, "isn't available"),
    (401, {"detail": "Invalid API key"}, "isn't available"),
    (409, {"error": "price_not_set"}, "isn't available"),
    (422, {"detail": [{"msg": "raw"}]}, "isn't available"),
    (400, ["not", "an", "object"], "isn't available"),
])
def test_refusals_are_not_retried_and_use_our_own_words(status, body, words):
    result, requests = charge_with(httpx.Response(status, json=body))

    assert result.status is ChargeStatus.NOT_CHARGED
    assert words in result.message
    assert "raw" not in result.message and "AUD" not in result.message
    assert len(requests) == 1


def test_an_expired_unconfirmed_charge_is_unconfirmed():
    result, _ = charge_with(httpx.Response(409, json={"error": "charge_unconfirmed_expired"}))

    assert result.status is ChargeStatus.UNCONFIRMED


def test_no_token_or_key_is_logged(caplog):
    caplog.set_level(logging.DEBUG, logger="services")
    charge_with(UNCONFIRMED)

    assert "user-token" not in caplog.text
    assert "simplr_owner_" not in caplog.text
