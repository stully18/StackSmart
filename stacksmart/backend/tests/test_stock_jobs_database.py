"""Both Stock of the Day jobs against the Neon test branch, with stubbed prices.

Uses dates in 2001 so real test-branch picks are never touched, and an
`as_of` just after them so the end-of-day job skips every later pick.
"""

from datetime import date

import pandas as pd
import pytest

from app.jobs import eod_backfill_job, morning_pick_job
from app.services import stock_of_the_day_query_service as query_service

pytestmark = pytest.mark.database

PICK_DATE = date(2001, 3, 6)
DAYS = pd.bdate_range("2001-01-15", periods=70)


@pytest.fixture(autouse=True)
def clean_picks(owner, monkeypatch):
    # The jobs look at the 60 newest picks; make sure the 2001 ones are included.
    monkeypatch.setattr(eod_backfill_job, "LOOKBACK_LIMIT", 100000)
    remove = lambda: owner.execute("DELETE FROM stock_picks WHERE pick_date < '2002-01-01'")
    remove()
    yield
    remove()


def _history(prices):
    return pd.DataFrame({"Close": prices, "Volume": [1000.0 + 10 * i for i in range(len(prices))]}, index=DAYS)


HISTORIES = {
    "SPY": _history([100 + i * 0.1 for i in range(70)]),
    "AAA": _history([50 + i * 1.5 for i in range(70)]),
    "BBB": _history([80 - i * 0.2 for i in range(70)]),
}


@pytest.fixture
def morning(monkeypatch):
    monkeypatch.setattr(morning_pick_job, "is_within_execution_window", lambda: True)
    monkeypatch.setattr(morning_pick_job, "select_shortlist", lambda: ["AAA", "BBB"])
    monkeypatch.setattr(
        morning_pick_job, "get_price_history",
        lambda ticker, period="3mo": HISTORIES[ticker][HISTORIES[ticker].index.date <= PICK_DATE])
    monkeypatch.setattr(morning_pick_job, "get_analyst_revision_counts", lambda t: (2, 0) if t == "AAA" else (0, 1))
    # No news, so the weights are rescaled and the view has to match that.
    monkeypatch.setattr(morning_pick_job, "get_news_items_for_ticker", lambda t: [])
    return morning_pick_job


def test_stored_pick_reads_back_exactly_as_the_job_scored_it(morning, owner):
    row = morning.run(pick_date=PICK_DATE)
    assert row["ticker"] == "AAA"
    stored = query_service.get_pick(PICK_DATE.isoformat())
    assert set(stored) == {"pick_date", "ticker", "composite_score", "factor_breakdown", "created_at"}
    assert stored["pick_date"] == "2001-03-06" and stored["ticker"] == "AAA"
    assert stored["composite_score"] == pytest.approx(row["composite_score"])
    assert set(stored["factor_breakdown"]) == set(row["factor_breakdown"])
    for factor, detail in row["factor_breakdown"].items():
        assert stored["factor_breakdown"][factor] == pytest.approx(detail), factor
    assert stored["factor_breakdown"]["news_sentiment"] == {
        "raw_value": None, "zscore": 0, "weight": 0, "weighted_contribution": 0}
    assert owner.execute(
        "SELECT count(*) FROM stock_pick_factors WHERE pick_date = %s", (PICK_DATE,)).fetchone()[0] == 6


def test_second_run_keeps_the_published_pick(morning, monkeypatch):
    morning.run(pick_date=PICK_DATE)
    first = query_service.get_pick(PICK_DATE.isoformat())
    monkeypatch.setattr(morning, "select_shortlist", lambda: pytest.fail("must not recompute"))
    assert morning.run(pick_date=PICK_DATE) == first


def test_two_runs_at_once_publish_one_pick(morning, monkeypatch):
    morning.run(pick_date=PICK_DATE)
    first = query_service.get_pick(PICK_DATE.isoformat())
    # This run checked for a pick before the other one stored it.
    answers = iter([None, first])
    monkeypatch.setattr(morning, "get_pick", lambda pick_date: next(answers))
    monkeypatch.setattr(morning, "select_shortlist", lambda: ["BBB"])
    assert morning.run(pick_date=PICK_DATE) == first
    assert query_service.get_pick(PICK_DATE.isoformat()) == first


def test_non_trading_day_writes_nothing(morning):
    assert morning.run(pick_date=date(2001, 3, 4)) is None  # a Sunday
    assert query_service.get_pick("2001-03-04") is None


@pytest.fixture
def backfill(morning, monkeypatch):
    morning.run(pick_date=PICK_DATE)

    def run(as_of):
        def price_history(ticker, period="3mo", force_refresh=False):
            assert force_refresh is True
            return HISTORIES[ticker][HISTORIES[ticker].index.date <= as_of]
        monkeypatch.setattr(eod_backfill_job, "get_price_history", price_history)
        return eod_backfill_job.run(as_of=as_of)

    return run


def _performance():
    return next(r for r in query_service.get_performance_history(100000) if r["pick_date"] == "2001-03-06")


def test_backfill_fills_windows_as_they_come_due_and_then_stops(backfill, owner):
    assert backfill(PICK_DATE) == 0  # nothing has closed after the pick yet

    after = [day.date() for day in DAYS if day.date() > PICK_DATE]
    assert backfill(after[4]) == 1
    row = _performance()
    aaa = HISTORIES["AAA"]["Close"]
    spy = HISTORIES["SPY"]["Close"]
    at = lambda closes, day: closes[pd.Timestamp(day)]
    assert set(row) == {
        "pick_date", "ticker", "price_at_pick", "price_1d", "price_5d", "price_20d",
        "return_1d", "return_5d", "return_20d", "spy_return_1d", "spy_return_5d", "spy_return_20d"}
    assert row["price_at_pick"] == pytest.approx(at(aaa, PICK_DATE))
    assert row["return_5d"] == pytest.approx(at(aaa, after[4]) / at(aaa, PICK_DATE) - 1)
    assert row["spy_return_1d"] == pytest.approx(at(spy, after[0]) / at(spy, PICK_DATE) - 1)
    assert row["return_20d"] is None

    assert backfill(after[4]) == 1  # a retry updates the same rows
    assert backfill(after[19]) == 1
    assert _performance()["return_20d"] == pytest.approx(at(aaa, after[19]) / at(aaa, PICK_DATE) - 1)
    assert owner.execute(
        "SELECT count(*) FROM stock_pick_prices WHERE pick_date = %s", (PICK_DATE,)).fetchone()[0] == 4
    assert backfill(after[20]) == 0  # complete


def test_forced_rerun_with_a_new_ticker_drops_the_old_tickers_prices(morning, backfill, monkeypatch, owner):
    after = [day.date() for day in DAYS if day.date() > PICK_DATE]
    backfill(after[4])
    count = lambda: owner.execute(
        "SELECT count(*) FROM stock_pick_prices WHERE pick_date = %s", (PICK_DATE,)).fetchone()[0]
    assert morning.run(pick_date=PICK_DATE, force=True)["ticker"] == "AAA"
    assert count() == 3
    monkeypatch.setattr(morning, "select_shortlist", lambda: ["BBB"])
    assert morning.run(pick_date=PICK_DATE, force=True)["ticker"] == "BBB"
    assert count() == 0
    assert query_service.get_pick(PICK_DATE.isoformat())["ticker"] == "BBB"


def test_api_returns_picks_and_performance_as_numbers(backfill, api, make_user):
    after = [day.date() for day in DAYS if day.date() > PICK_DATE]
    backfill(after[4])
    user = api(make_user())
    pick = user.get("/api/stock-of-the-day").json()
    assert isinstance(pick["composite_score"], float)
    assert user.get("/api/stock-of-the-day/history?days=365").json()["picks"]
    body = user.get("/api/stock-of-the-day/performance?days=365").json()
    assert set(body["summary"]) == {"1d", "5d", "20d"}
    assert isinstance(body["performance"][-1]["return_1d"], float)
