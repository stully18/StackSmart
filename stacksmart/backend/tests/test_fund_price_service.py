"""Prices stored with a plan are real or missing, never invented."""

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from app.services import fund_price_service as prices


@pytest.fixture(autouse=True)
def without_cache(monkeypatch):
    monkeypatch.setattr(prices, "get_cached_or_fetch", lambda provider, key, ttl, fetch: fetch())


def _provider(monkeypatch, closes, last_day):
    history = pd.DataFrame({"Close": closes}, index=pd.date_range(end=last_day, periods=len(closes), freq="D"))
    monkeypatch.setattr(prices.yf, "Ticker", lambda ticker: type("T", (), {"history": lambda self, **k: history})())


def test_latest_close_is_used(monkeypatch):
    _provider(monkeypatch, [600.0, 612.345678], datetime.now(timezone.utc).date())
    assert prices.get_prices(["VOO"]) == {"VOO": 612.3457}


def test_stale_empty_and_failed_lookups_are_none(monkeypatch):
    _provider(monkeypatch, [600.0], datetime.now(timezone.utc).date() - timedelta(days=30))
    assert prices.get_prices(["VOO"]) == {"VOO": None}
    _provider(monkeypatch, [], datetime.now(timezone.utc).date())
    assert prices.get_prices(["VOO"]) == {"VOO": None}

    def fail(ticker):
        raise ConnectionError("down")
    monkeypatch.setattr(prices.yf, "Ticker", fail)
    assert prices.get_prices(["VOO", "BND"]) == {"VOO": None, "BND": None}


def test_lookups_stop_when_the_time_budget_is_spent(monkeypatch):
    monkeypatch.setattr(prices, "TOTAL_BUDGET_SECONDS", 0)
    monkeypatch.setattr(prices, "_latest_price", lambda ticker: pytest.fail("no time left"))
    assert prices.get_prices(["VOO"]) == {"VOO": None}
