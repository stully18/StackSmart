"""Unit tests for the daily Stock of the Day generation job."""

from datetime import date, datetime

import pandas as pd
import pytest

from app.jobs import morning_pick_job as job
from app.services.stock_of_the_day_service import DEFAULT_WEIGHTS


def _price_history(prices, volumes=None):
    dates = pd.date_range("2026-01-01", periods=len(prices), freq="D")
    volumes = volumes or [1000] * len(prices)
    return pd.DataFrame({"Close": prices, "Volume": volumes}, index=dates)


class _FakeStore:
    """Replaces the job's database steps; the SQL is covered in
    test_stock_jobs_database.py."""

    def __init__(self, monkeypatch, existing=None):
        self.stored = []
        monkeypatch.setattr(job, "get_pick", lambda pick_date: existing)
        monkeypatch.setattr(job, "_load_active_weights", lambda: (1, DEFAULT_WEIGHTS))
        monkeypatch.setattr(job, "_store_pick", self._store)

    def _store(self, pick_date, ticker, weights_version, breakdown, force):
        self.stored.append((pick_date, ticker, weights_version, force))
        return True


class TestIsWithinExecutionWindow:
    def test_inside_window_is_true(self):
        now = datetime(2026, 7, 6, 10, 5, tzinfo=job.EASTERN)
        assert job.is_within_execution_window(now) is True

    def test_before_window_is_false(self):
        now = datetime(2026, 7, 6, 9, 30, tzinfo=job.EASTERN)
        assert job.is_within_execution_window(now) is False

    def test_after_window_is_false(self):
        now = datetime(2026, 7, 6, 11, 0, tzinfo=job.EASTERN)
        assert job.is_within_execution_window(now) is False

    def test_wrong_dst_offset_trigger_is_rejected(self):
        # A cron trigger firing at 14:05 UTC during EST (when it should have
        # fired at 15:05 UTC) lands at 9:05 ET, outside the window.
        from zoneinfo import ZoneInfo
        now_utc = datetime(2026, 1, 6, 14, 5, tzinfo=ZoneInfo("UTC"))  # EST in January
        assert job.is_within_execution_window(now_utc) is False


class TestRun:
    @pytest.fixture(autouse=True)
    def always_within_window(self, monkeypatch):
        """These tests aren't exercising the scheduling-window guard itself
        (that's TestIsWithinExecutionWindow above), so default it to True."""
        monkeypatch.setattr(job, "is_within_execution_window", lambda: True)

    def test_skips_on_non_trading_day(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: False)
        called = []
        monkeypatch.setattr(job, "select_shortlist", lambda: called.append(1))

        assert job.run(pick_date=date(2026, 7, 4)) is None
        assert called == []

    def test_skips_outside_execution_window(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: True)
        monkeypatch.setattr(job, "is_within_execution_window", lambda: False)
        called = []
        monkeypatch.setattr(job, "get_pick", lambda pick_date: called.append(1))

        assert job.run(pick_date=date(2026, 7, 6)) is None
        assert called == []

    def test_raises_when_shortlist_empty(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: True)
        monkeypatch.setattr(job, "select_shortlist", lambda: [])
        _FakeStore(monkeypatch)

        with pytest.raises(job.MorningPickJobError):
            job.run(pick_date=date(2026, 7, 6))

    def test_raises_when_spy_fetch_fails(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: True)
        monkeypatch.setattr(job, "select_shortlist", lambda: ["AAA"])
        _FakeStore(monkeypatch)

        def raise_error(*a, **k):
            raise Exception("yfinance down")

        monkeypatch.setattr(job, "get_price_history", raise_error)

        with pytest.raises(job.MorningPickJobError):
            job.run(pick_date=date(2026, 7, 6))

    def test_happy_path_picks_highest_scorer_and_upserts(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: True)
        monkeypatch.setattr(job, "select_shortlist", lambda: ["AAA", "BBB"])

        spy_history = _price_history([100 + i * 0.1 for i in range(30)])

        def fake_price_history(ticker, period="3mo"):
            if ticker == "SPY":
                return spy_history
            if ticker == "AAA":
                return _price_history([100 + i * 3 for i in range(30)])
            return _price_history([100 + i * 0.1 for i in range(30)])

        monkeypatch.setattr(job, "get_price_history", fake_price_history)
        monkeypatch.setattr(job, "get_analyst_revision_counts", lambda t: (0, 0))
        monkeypatch.setattr(job, "get_news_items_for_ticker", lambda t: [])

        store = _FakeStore(monkeypatch)

        result = job.run(pick_date=date(2026, 7, 6))

        assert result["ticker"] == "AAA"
        assert store.stored == [(date(2026, 7, 6), "AAA", 1, False)]

    def test_existing_pick_is_returned_unchanged_without_force(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: True)
        called = []
        monkeypatch.setattr(job, "select_shortlist", lambda: called.append(1))

        existing_row = {"pick_date": "2026-07-06", "ticker": "ZZZ", "composite_score": 0.5, "factor_breakdown": {}}
        store = _FakeStore(monkeypatch, existing=existing_row)

        result = job.run(pick_date=date(2026, 7, 6))

        assert result == existing_row
        assert called == []  # never even got to computing a new pick
        assert store.stored == []  # never wrote anything

    def test_force_recomputes_even_when_pick_exists(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: True)
        monkeypatch.setattr(job, "select_shortlist", lambda: ["AAA"])

        spy_history = _price_history([100 + i * 0.1 for i in range(30)])
        monkeypatch.setattr(
            job,
            "get_price_history",
            lambda t, period="3mo": spy_history if t == "SPY" else _price_history([100 + i for i in range(30)]),
        )
        monkeypatch.setattr(job, "get_analyst_revision_counts", lambda t: (0, 0))
        monkeypatch.setattr(job, "get_news_items_for_ticker", lambda t: [])

        existing_row = {"pick_date": "2026-07-06", "ticker": "ZZZ", "composite_score": 0.5, "factor_breakdown": {}}
        store = _FakeStore(monkeypatch, existing=existing_row)

        result = job.run(pick_date=date(2026, 7, 6), force=True)

        assert result["ticker"] == "AAA"
        assert store.stored == [(date(2026, 7, 6), "AAA", 1, True)]

    def test_ticker_with_broken_price_history_is_skipped_not_fatal(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: True)
        monkeypatch.setattr(job, "select_shortlist", lambda: ["AAA", "BROKEN"])

        spy_history = _price_history([100 + i * 0.1 for i in range(30)])

        def fake_price_history(ticker, period="3mo"):
            if ticker == "SPY":
                return spy_history
            if ticker == "BROKEN":
                raise Exception("yfinance is down")
            return _price_history([100 + i * 2 for i in range(30)])

        monkeypatch.setattr(job, "get_price_history", fake_price_history)
        monkeypatch.setattr(job, "get_analyst_revision_counts", lambda t: (0, 0))
        monkeypatch.setattr(job, "get_news_items_for_ticker", lambda t: [])
        _FakeStore(monkeypatch)

        result = job.run(pick_date=date(2026, 7, 6))

        assert result["ticker"] == "AAA"

    def test_analyst_fetch_failure_degrades_factor_not_whole_ticker(self, monkeypatch):
        monkeypatch.setattr(job, "is_trading_day", lambda d: True)
        monkeypatch.setattr(job, "select_shortlist", lambda: ["AAA"])

        spy_history = _price_history([100 + i * 0.1 for i in range(30)])
        monkeypatch.setattr(
            job,
            "get_price_history",
            lambda t, period="3mo": spy_history if t == "SPY" else _price_history([100 + i for i in range(30)]),
        )

        def raise_analyst(t):
            raise Exception("yfinance analyst endpoint down")

        monkeypatch.setattr(job, "get_analyst_revision_counts", raise_analyst)
        monkeypatch.setattr(job, "get_news_items_for_ticker", lambda t: [])
        _FakeStore(monkeypatch)

        result = job.run(pick_date=date(2026, 7, 6))

        assert result["ticker"] == "AAA"
        assert result["factor_breakdown"]["analyst_revision"]["raw_value"] is None

    def test_nan_factors_count_as_missing(self, monkeypatch):
        monkeypatch.setattr(job, "get_price_history", lambda t: _price_history([100 + i for i in range(30)]))
        monkeypatch.setattr(job, "get_analyst_revision_counts", lambda t: (1, 0))
        monkeypatch.setattr(job, "get_news_items_for_ticker", lambda t: [])
        monkeypatch.setattr(job, "calculate_volume_anomaly", lambda volumes: float("nan"))

        factors = job._safe_compute_raw_factors("AAA", _price_history([100.0] * 30)["Close"])

        assert factors["volume"] is None and factors["analyst_revision"] == 1
