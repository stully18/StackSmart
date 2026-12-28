"""Backfill 1d/5d/20d performance for past Stock of the Day picks.

For each recent pick, checks how many trading days have elapsed since
pick_date and stores the pick's and SPY's price for each 1/5/20-day window
that has now come due (returns are calculated by the stock_pick_performance
view). Trading-day counting comes
directly from the fetched price series (it only contains days the market was
open), so no separate market-calendar dependency is needed here.

Uses force_refresh=True for every price fetch: the morning job populates
the same daily-TTL cache keys hours earlier with an intraday bar, so a
plain cached read here after close would silently return that stale
intraday price instead of the actual closing price.

Idempotent: re-running always recomputes the pick-day price and any due windows
and upserts on (pick_date, horizon_days), so a retry after a partial
failure just re-fills what's still missing rather than erroring or
duplicating. A failure fetching one ticker's history is logged and that
pick is skipped for this run (retried next run); a failure on the initial
query for which picks need backfilling is NOT caught here, so it propagates
and the process exits non-zero — that one is a real "the whole job can't
proceed" failure, not a per-item one.

Run daily after market close: python -m app.jobs.eod_backfill_job
Scheduled via Railway cron (dashboard-configured; see morning_pick_job.py's
module docstring for the DST-safe scheduling approach shared by both jobs).
"""

import sys
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import pandas as pd

from app.services import db
from app.services.stock_of_the_day_data_provider import get_price_history

WINDOWS = [1, 5, 20]
LOOKBACK_LIMIT = 60  # most recent picks to consider for backfill


def _fetch_recent_picks() -> List[Dict]:
    """Recent picks, each marked `complete` once every window has a return."""
    with db.transaction() as conn:
        return conn.execute(
            """
            SELECT k.pick_date, k.ticker,
                   coalesce(num_nulls(p.return_1d, p.return_5d, p.return_20d) = 0, false) AS complete
            FROM stock_picks k LEFT JOIN stock_pick_performance p ON p.pick_date = k.pick_date
            ORDER BY k.pick_date DESC LIMIT %s
            """,
            (LOOKBACK_LIMIT,),
        ).fetchall()


def _store_prices(pick_date: date, prices: Dict[int, Tuple[Optional[float], Optional[float]]]) -> None:
    with db.transaction() as conn, conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO stock_pick_prices (pick_date, horizon_days, pick_price, spy_price) VALUES (%s, %s, %s, %s)
            ON CONFLICT (pick_date, horizon_days) DO UPDATE SET
                pick_price = coalesce(excluded.pick_price, stock_pick_prices.pick_price),
                spy_price = coalesce(excluded.spy_price, stock_pick_prices.spy_price)
            """,
            [(pick_date, horizon, *pair) for horizon, pair in prices.items()],
        )


def _price_n_trading_days_after(closes: pd.Series, pick_date: date, n: int) -> Optional[float]:
    future = closes[closes.index.date > pick_date]
    if len(future) < n:
        return None
    return float(future.iloc[n - 1])


def _compute_prices(
    ticker: str, pick_date: date, spy_closes: pd.Series
) -> Optional[Dict[int, Tuple[Optional[float], Optional[float]]]]:
    """(pick price, SPY price) per horizon: 0 is the pick day, then each window
    that is due. None when nothing is due. Raises when the ticker has no prices."""
    ticker_closes = get_price_history(ticker, period="3mo", force_refresh=True)["Close"]
    if ticker_closes.empty:
        raise ValueError("empty price history")

    pick_day_closes = ticker_closes[ticker_closes.index.date <= pick_date]
    spy_pick_day_closes = spy_closes[spy_closes.index.date <= pick_date]
    if pick_day_closes.empty or spy_pick_day_closes.empty:
        return None

    prices: Dict[int, Tuple[Optional[float], Optional[float]]] = {}
    for window in WINDOWS:
        pair = (
            _price_n_trading_days_after(ticker_closes, pick_date, window),
            _price_n_trading_days_after(spy_closes, pick_date, window),
        )
        if pair != (None, None):
            prices[window] = pair

    if not prices:
        return None

    prices[0] = (float(pick_day_closes.iloc[-1]), float(spy_pick_day_closes.iloc[-1]))
    return prices


def run(as_of: Optional[date] = None) -> int:
    """Backfill prices due for an update as of `as_of` (default:
    today in America/New_York). Returns the count of picks written.

    The initial picks query and the SPY history fetch are not wrapped in
    try/except: if either fails, that's not a "skip this one item"
    situation — nothing in this run can proceed, so it propagates and the
    process exits non-zero (see __main__ below)."""
    as_of = as_of or datetime.now(ZoneInfo("America/New_York")).date()

    picks = _fetch_recent_picks()
    spy_closes = get_price_history("SPY", period="3mo", force_refresh=True)["Close"]

    written = 0
    skipped = []

    for pick in picks:
        pick_date = pick["pick_date"]
        if pick_date >= as_of:
            continue  # nothing can have closed yet for a pick made today
        if pick["complete"]:
            continue  # fully backfilled already

        try:
            prices = _compute_prices(pick["ticker"], pick_date, spy_closes)
        except Exception as e:
            print(f"[ERROR] Backfill: no price history for {pick['ticker']}: {type(e).__name__}: {str(e)}")
            skipped.append(f"{pick['ticker']} ({pick_date})")
            continue
        if prices is None:
            continue

        try:
            _store_prices(pick_date, prices)
            written += 1
        except Exception as e:
            print(f"[ERROR] Backfill: failed to write prices for {pick_date}: {str(e)}")
            skipped.append(f"{pick['ticker']} ({pick_date})")

    print(f"[INFO] EOD backfill: wrote prices for {written} pick(s) as of {as_of}.")
    if skipped:
        print(f"[WARN] EOD backfill: skipped {len(skipped)} pick(s), to retry next run: {', '.join(skipped)}")
    return written


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        print(f"[ERROR] EOD backfill job failed: {str(e)}")
        sys.exit(1)
