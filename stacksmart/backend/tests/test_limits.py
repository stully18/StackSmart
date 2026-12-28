"""Public routes cannot freeze the API, and oversized or non-finite input is refused."""

import asyncio
import inspect
import threading
import time

import httpx
import pandas as pd
import pytest

from app import main
from app.middleware import limits
from app.services import market_data_fetcher, market_data_service

LOAN = {"loan_type": "other", "loan_name": "A", "principal": 1000, "interest_rate": 0.05, "minimum_payment": 25}
MULTI = {"loans": [LOAN], "monthly_budget": 200}
SINGLE = {"loan": LOAN, "monthly_budget": 200}
PLAN = {"total_portfolio_value": 1000, "risk_tolerance": 5}


@pytest.fixture(autouse=True)
def fresh_market_caches(monkeypatch):
    monkeypatch.setattr(market_data_fetcher, "_cache", {})
    monkeypatch.setattr(market_data_service, "_cache", {})


@pytest.mark.parametrize("method,path", [
    ("post", "/api/market/quote"), ("post", "/api/market/etf-details"), ("post", "/api/market/batch-etf-data"),
    ("get", "/api/market/sp500-performance"), ("get", "/api/market/etf/VOO"),
])
def test_unused_market_routes_are_gone(client, method, path):
    assert getattr(client, method)(path).status_code == 404


def test_async_routes_are_only_the_reviewed_ones():
    # An async route that blocks stops every other request. These either do no
    # slow work or hand it to a thread.
    found = {r.path for r in main.app.routes if inspect.iscoroutinefunction(getattr(r, "endpoint", None))}
    assert {path for path in found if path not in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc")} == {
        "/", "/health", "/api/investments/create-plan", "/api/market/voo-live", "/api/plan/generate"}


@pytest.mark.parametrize("path,body", [("/api/market/voo-live", None), ("/api/investments/create-plan", PLAN)])
def test_slow_provider_does_not_block_other_requests(monkeypatch, path, body):
    """More slow requests than there are pool threads, yet other routes still answer."""
    release = threading.Event()
    calls = []

    def slow(*args, **kwargs):
        calls.append(args)
        release.wait(10)
        return pd.DataFrame()  # what Yahoo returns when it fails

    def slow_get(*args, **kwargs):
        slow(*args)
        raise ConnectionError("provider is down")

    monkeypatch.setattr(market_data_fetcher.yf, "download", slow)
    monkeypatch.setattr(market_data_service.requests, "get", slow_get)
    monkeypatch.setattr(market_data_service.time, "sleep", lambda seconds: None)

    async def scenario():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            send = (lambda: http.post(path, json=body)) if body else (lambda: http.get(path))
            slow_requests = [asyncio.create_task(send()) for _ in range(60)]
            try:
                await asyncio.sleep(0.2)
                started = time.monotonic()
                health = await asyncio.wait_for(http.get("/health"), 5)
                compute = await asyncio.wait_for(http.post("/api/optimize-multi-loan", json=MULTI), 5)
                waited = time.monotonic() - started
            finally:
                release.set()
            return health, compute, waited, await asyncio.gather(*slow_requests)

    health, compute, waited, responses = asyncio.run(scenario())
    assert health.status_code == compute.status_code == 200 and waited < 2
    assert {response.status_code for response in responses} == {200}
    # The failure is remembered: one attempt (a quote and returns for each of 4 funds), not 60.
    assert len(calls) == (8 if body else 1)


class TestBodySize:
    TOO_BIG = b'{"loans": "' + b"x" * limits.MAX_BODY_BYTES + b'"}'

    def test_declared_length(self, client):
        response = client.post("/api/optimize-multi-loan", content=self.TOO_BIG, headers={"Origin": "https://stacksmart.dev"})
        assert response.status_code == 413 and isinstance(response.json()["detail"], str)
        assert response.headers["access-control-allow-origin"] == "https://stacksmart.dev"

    def test_chunked_body_without_a_length(self):
        sent = []

        async def chunks():
            for _ in range(1000):
                sent.append(1)
                yield b"x" * 4096

        async def scenario():
            transport = httpx.ASGITransport(app=main.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
                return await http.post("/api/optimize-multi-loan", content=chunks())

        assert asyncio.run(scenario()).status_code == 413
        assert len(sent) < 40  # stopped reading at the limit

    def test_understated_length(self):
        """Count what arrives, whatever Content-Length claims."""
        messages, sent = [{"type": "http.request", "body": self.TOO_BIG, "more_body": False}], []

        async def scenario():
            async def receive():
                return messages.pop(0)

            async def send(message):
                sent.append(message)

            async def app(*_):
                pytest.fail("must not reach the app")

            scope = {"type": "http", "method": "POST", "path": "/", "headers": [(b"content-length", b"5")]}
            await limits.BodySizeLimitMiddleware(app)(scope, receive, send)

        asyncio.run(scenario())
        assert sent[0]["status"] == 413

    def test_fifty_loans_with_long_escaped_names_fit(self, client):
        loans = [{**LOAN, "loan_name": "\u00e9" * 120}] * 50
        assert client.post("/api/optimize-multi-loan", json={**MULTI, "loans": loans}).status_code == 200


def test_loans_are_capped_at_fifty(client):
    assert client.post("/api/optimize-multi-loan", json={**MULTI, "loans": [LOAN] * 51}).status_code == 422


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e999"])
@pytest.mark.parametrize("path,template", [
    ("/api/optimize-multi-loan", '{"loans":[{"principal":%s,"interest_rate":0.05,"minimum_payment":5}],"monthly_budget":5}'),
    ("/api/optimize-multi-loan", '{"loans":[{"principal":5,"interest_rate":%s,"minimum_payment":5}],"monthly_budget":5}'),
    ("/api/optimize-multi-loan", '{"loans":[{"principal":5,"interest_rate":0.05,"minimum_payment":%s}],"monthly_budget":5}'),
    ("/api/optimize-multi-loan", '{"loans":[{"principal":5,"interest_rate":0.05,"minimum_payment":5}],"monthly_budget":%s}'),
    ("/api/optimize-multi-loan", '{"loans":[{"principal":5,"interest_rate":0.05,"minimum_payment":5}],"monthly_budget":5,'
                                 '"market_assumptions":{"expected_annual_return":%s}}'),
    ("/api/optimize", '{"loan":{"principal":5,"interest_rate":0.05,"minimum_payment":5},"monthly_budget":%s}'),
    ("/api/optimize", '{"loan":{"principal":%s,"interest_rate":0.05,"minimum_payment":5},"monthly_budget":5}'),
    ("/api/investments/create-plan", '{"total_portfolio_value":%s,"risk_tolerance":5}'),
    ("/api/investments/create-plan", '{"total_portfolio_value":5,"risk_tolerance":5,"monthly_contribution":%s}'),
    ("/api/investments/create-plan", '{"total_portfolio_value":5,"risk_tolerance":%s}'),
])
def test_non_finite_numbers_are_422(client, path, template, value):
    response = client.post(path, content=template % value, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


@pytest.mark.parametrize("value", ["NaN", "Infinity"])
@pytest.mark.parametrize("path,template", [
    ("/api/profile", '{"monthly_budget":%s}'),
    ("/api/loans/860dc360-609f-4b7d-9e70-ec93fe6414d3",
     '{"loan_type":"other","loan_name":"A","principal":%s,"interest_rate_percent":5,"minimum_payment":1}'),
])
def test_non_finite_saved_data_is_422(client, issuer, path, template, value):
    assert client.put(path, content=template % value, headers=issuer.headers()).status_code == 422


class TestRateLimit:
    @pytest.fixture(autouse=True)
    def small_limit(self, monkeypatch):
        monkeypatch.setattr(limits, "PUBLIC_REQUESTS_PER_MINUTE", 3)
        monkeypatch.setattr(limits.time, "time", lambda: 1_000_000_000.0)

    def _codes(self, client, headers, times=4):
        return [client.post("/api/optimize", json=SINGLE, headers=h).status_code for h in [headers] * times]

    def test_limits_each_client_separately_on_railway(self, client, monkeypatch):
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "test")
        assert self._codes(client, {"X-Real-IP": "203.0.113.1"}) == [200, 200, 200, 429]
        assert self._codes(client, {"X-Real-IP": "203.0.113.2"}, 1) == [200]
        refused = client.post("/api/optimize", json=SINGLE, headers={"X-Real-IP": "203.0.113.1"})
        assert refused.headers["retry-after"] and isinstance(refused.json()["detail"], str)
        # The next minute starts again.
        monkeypatch.setattr(limits.time, "time", lambda: 1_000_000_060.0)
        assert self._codes(client, {"X-Real-IP": "203.0.113.1"}, 1) == [200]

    def test_forwarded_for_cannot_dodge_the_limit(self, client, monkeypatch):
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "test")
        codes = [client.post("/api/optimize", json=SINGLE, headers={
            "X-Real-IP": "203.0.113.1", "X-Forwarded-For": f"198.51.100.{n}"}).status_code for n in range(4)]
        assert codes[-1] == 429

    def test_address_headers_are_ignored_off_railway(self, client, monkeypatch):
        monkeypatch.delenv("RAILWAY_ENVIRONMENT_NAME", raising=False)
        codes = [client.post("/api/optimize", json=SINGLE, headers={"X-Real-IP": f"203.0.113.{n}"}).status_code
                 for n in range(4)]
        assert codes[-1] == 429

    @pytest.mark.parametrize("values,expected", [
        (["203.0.113.1"], "203.0.113.1"), (["2001:db8::1"], "2001:db8::/64"), (["2001:db8::ffff"], "2001:db8::/64"),
        ([], "unknown"), (["junk"], "unknown"), (["203.0.113.1", "198.51.100.1"], "unknown"),
    ])
    def test_client_address(self, monkeypatch, values, expected):
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "test")
        scope = {"type": "http", "headers": [(b"x-real-ip", v.encode()) for v in values], "client": ("10.0.0.1", 1)}
        assert limits.client_address(limits.Request(scope)) == expected

    def test_memory_is_bounded(self, monkeypatch):
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "test")
        monkeypatch.setattr(limits, "MAX_TRACKED_CLIENTS", 5)
        monkeypatch.setattr(limits, "PUBLIC_REQUESTS_PER_MINUTE", 1000)
        for n in range(50):
            scope = {"type": "http", "headers": [(b"x-real-ip", f"203.0.113.{n}".encode())]}
            asyncio.run(limits.limit_public_requests(limits.Request(scope)))
        assert len(limits._windows) <= 6

    def test_generation_has_its_own_threads_and_more_than_the_shared_pool(self):
        assert main.AI_GENERATION_THREADS.total_tokens == 64

    def test_ai_plan_generation_is_never_limited(self):
        limited = {r.path for r in main.app.routes for d in getattr(r, "dependencies", [])
                   if d.dependency is limits.limit_public_requests}
        assert limited == {
            "/api/optimize", "/api/optimize-multi-loan", "/api/investments/create-plan", "/api/market/voo-live"}
