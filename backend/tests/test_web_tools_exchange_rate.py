"""get_exchange_rate: the second host is asked only when the first one is down."""

import json

import httpx
import pytest

import web_tools

BODY = {"amount": 1, "base": "USD", "date": "2026-01-02", "rates": {"EUR": 0.9}}


@pytest.fixture
def hosts(monkeypatch):
    """Serve canned answers per host and record which hosts were called."""
    answers, calls = {}, []

    def handler(request):
        calls.append(request.url.host)
        answer = answers[request.url.host]
        if isinstance(answer, Exception):
            raise answer
        return answer

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        web_tools.httpx, "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )
    return answers, calls


async def _run():
    args = json.dumps({"from_currency": "usd", "to_currency": "eur", "amount": 10})
    return json.loads(await web_tools.execute_web_tool("get_exchange_rate", args))


async def test_first_host_answers(hosts):
    answers, calls = hosts
    answers["api.frankfurter.dev"] = httpx.Response(200, json=BODY)
    assert (await _run())["converted"] == 9.0
    assert calls == ["api.frankfurter.dev"]


@pytest.mark.parametrize("failure", [httpx.ConnectError("down"), httpx.Response(503), httpx.Response(200, text="<html>")])
async def test_second_host_used_when_first_is_down(hosts, failure):
    answers, calls = hosts
    answers["api.frankfurter.dev"] = failure
    answers["allratestoday.com"] = httpx.Response(200, json=BODY)
    out = await _run()
    assert out["rate"] == 0.9 and out["date"] == "2026-01-02"
    assert calls == ["api.frankfurter.dev", "allratestoday.com"]


async def test_unknown_currency_does_not_reach_second_host(hosts):
    answers, calls = hosts
    answers["api.frankfurter.dev"] = httpx.Response(404, json={"message": "not found"})
    assert "error" in await _run()
    assert calls == ["api.frankfurter.dev"]


async def test_error_when_both_are_down(hosts):
    answers, _ = hosts
    answers["api.frankfurter.dev"] = httpx.ConnectError("down")
    answers["allratestoday.com"] = httpx.ConnectError("down")
    assert (await _run())["error"].startswith("Failed to fetch exchange rate")
