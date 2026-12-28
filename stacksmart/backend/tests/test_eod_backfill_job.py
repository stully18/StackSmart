"""Unit tests for the EOD performance backfill job."""

from datetime import date

import pandas as pd
import pytest

from app.jobs import eod_backfill_job as job


def _use_picks(monkeypatch, picks):
    """Replace the job's database steps; returns the prices it would store."""
    stored = {}
    monkeypatch.setattr(job, "_fetch_recent_picks", lambda: picks)
    monkeypatch.setattr(job, "_store_prices", lambda pick_date, prices: stored.update({pick_date: prices}))
    return stored


def _pick(pick_date, ticker="AAA", complete=False):
    return {"pick_date": date.fromisoformat(pick_date), "ticker": ticker, "complete": complete}


def _flat_spy_history(as_of, periods=30):
    dates = pd.bdate_range(end=as_of, periods=periods)
    return pd.DataFrame({"Close": [200.0] * periods}, index=dates)


class TestRun:
    def test_backfills_windows_that_have_elapsed_and_skips_ones_that_havent(self, monkeypatch):
        pick_date_iso = "2026-06-01"
        dates = pd.bdate_range("2026-06-01", periods=25)
        ticker_prices = [100 + i for i in range(25)]
        spy_prices = [200 + i * 0.5 for i in range(25)]
        ticker_history = pd.DataFrame({"Close": ticker_prices}, index=dates)
        spy_history = pd.DataFrame({"Close": spy_prices}, index=dates)

        as_of = dates[10].date()  # only 10 trading days elapsed since pick_date

        def fake_price_history(ticker, period="3mo", force_refresh=False):
            assert force_refresh is True  # EOD must always bypass the cache
            full = spy_history if ticker == "SPY" else ticker_history
            return full[full.index.date <= as_of]

        monkeypatch.setattr(job, "get_price_history", fake_price_history)

        stored = _use_picks(monkeypatch, [_pick(pick_date_iso)])

        written = job.run(as_of=as_of)

        assert written == 1
        # Horizon 0 is the pick day; the 20-day window has not elapsed yet.
        assert stored == {date(2026, 6, 1): {0: (100.0, 200.0), 1: (101.0, 200.5), 5: (105.0, 202.5)}}

    def test_pick_made_today_is_skipped(self, monkeypatch):
        as_of = date(2026, 6, 1)
        _use_picks(monkeypatch, [_pick(as_of.isoformat())])
        # SPY is still fetched once up front regardless; only a per-ticker
        # fetch for "AAA" would indicate the skip logic didn't fire.
        monkeypatch.setattr(
            job,
            "get_price_history",
            lambda ticker, period="3mo", force_refresh=False: _flat_spy_history(as_of)
            if ticker == "SPY"
            else pytest.fail("should not fetch a skipped ticker's history"),
        )

        written = job.run(as_of=as_of)

        assert written == 0

    def test_fully_backfilled_pick_is_skipped(self, monkeypatch):
        pick_date_iso = "2026-05-01"
        as_of = date(2026, 7, 1)
        stored = _use_picks(monkeypatch, [_pick(pick_date_iso, complete=True)])
        monkeypatch.setattr(
            job,
            "get_price_history",
            lambda ticker, period="3mo", force_refresh=False: _flat_spy_history(as_of)
            if ticker == "SPY"
            else pytest.fail("should not fetch a fully-backfilled ticker's history"),
        )

        written = job.run(as_of=as_of)

        assert written == 0
        assert stored == {}

    def test_price_fetch_failure_for_one_ticker_does_not_crash(self, monkeypatch):
        as_of = date(2026, 6, 15)
        _use_picks(monkeypatch, [_pick("2026-06-01", ticker="BROKEN")])

        def fake_price_history(ticker, period="3mo", force_refresh=False):
            if ticker == "SPY":
                return _flat_spy_history(as_of)
            raise Exception("yfinance is down for this ticker")

        monkeypatch.setattr(job, "get_price_history", fake_price_history)

        written = job.run(as_of=as_of)

        assert written == 0

    @pytest.mark.parametrize("empty", [
        pd.DataFrame(columns=["Close", "Volume"]), pd.DataFrame({"Close": []}, index=pd.DatetimeIndex([])),
    ])
    def test_empty_history_for_one_ticker_skips_it_and_continues(self, monkeypatch, capsys, empty):
        as_of = date(2026, 6, 15)
        stored = _use_picks(monkeypatch, [_pick("2026-06-02", ticker="EMPTY"), _pick("2026-06-01", ticker="AAA")])
        monkeypatch.setattr(
            job, "get_price_history",
            lambda ticker, period="3mo", force_refresh=False: empty if ticker == "EMPTY" else _flat_spy_history(as_of))

        assert job.run(as_of=as_of) == 1

        assert list(stored) == [date(2026, 6, 1)]
        assert "skipped 1 pick(s), to retry next run: EMPTY (2026-06-02)" in capsys.readouterr().out

    def test_spy_fetch_failure_propagates_and_does_not_report_success(self, monkeypatch):
        _use_picks(monkeypatch, [_pick("2026-06-01")])

        def raise_error(*a, **k):
            raise Exception("yfinance is down")

        monkeypatch.setattr(job, "get_price_history", raise_error)

        with pytest.raises(Exception):
            job.run(as_of=date(2026, 6, 15))

    def test_initial_picks_query_failure_propagates(self, monkeypatch):
        def refuse():
            raise ConnectionError("connection refused")

        monkeypatch.setattr(job, "_fetch_recent_picks", refuse)
        monkeypatch.setattr(job, "get_price_history", lambda *a, **k: pytest.fail("should not reach price fetch"))

        with pytest.raises(Exception):
            job.run(as_of=date(2026, 6, 15))
