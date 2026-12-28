"""Read-only queries against the Stock of the Day tables.

Kept separate from stock_of_the_day_service.py (pure scoring computation) and
stock_of_the_day_data_provider.py (external market data + cache) — this
module only reads what the cron job has already written to the database.
"""

from typing import Dict, List, Optional

from app.services import db

PICK_COLUMNS = "pick_date::text AS pick_date, ticker, composite_score, factor_breakdown, created_at"
PERFORMANCE_COLUMNS = (
    "pick_date::text AS pick_date, ticker, price_at_pick, price_1d, price_5d, price_20d, "
    "return_1d, return_5d, return_20d, spy_return_1d, spy_return_5d, spy_return_20d"
)


def get_latest_pick() -> Optional[Dict]:
    """Most recent Stock of the Day pick, or None if the cron job hasn't run yet."""
    picks = get_pick_history(1)
    return picks[0] if picks else None


def get_pick(pick_date: str) -> Optional[Dict]:
    with db.transaction() as conn:
        return conn.execute(
            f"SELECT {PICK_COLUMNS} FROM stock_pick_results WHERE pick_date = %s", (pick_date,)
        ).fetchone()


def get_pick_history(days: int = 30) -> List[Dict]:
    """Most recent `days` picks, newest first."""
    with db.transaction() as conn:
        return conn.execute(
            f"SELECT {PICK_COLUMNS} FROM stock_pick_results ORDER BY stock_pick_results.pick_date DESC LIMIT %s",
            (days,),
        ).fetchall()


def get_performance_history(days: int = 90) -> List[Dict]:
    """Most recent `days` backfilled performance rows, newest first."""
    with db.transaction() as conn:
        return conn.execute(
            f"""
            SELECT {PERFORMANCE_COLUMNS} FROM stock_pick_performance
            ORDER BY stock_pick_performance.pick_date DESC LIMIT %s
            """,
            (days,),
        ).fetchall()


def get_performance_summary(records: List[Dict]) -> Dict:
    """Aggregate win-rate/avg-return stats for the 1d/5d/20d windows.

    Each window is computed only from rows where that window has already
    been backfilled (return_Nd and spy_return_Nd both non-null), since 1d,
    5d, and 20d windows land at different times after the pick date.
    """

    def _window_stats(return_key: str, spy_key: str) -> Optional[Dict]:
        pairs = [
            (row[return_key], row[spy_key])
            for row in records
            if row.get(return_key) is not None and row.get(spy_key) is not None
        ]
        if not pairs:
            return None
        avg_return = sum(p[0] for p in pairs) / len(pairs)
        avg_spy_return = sum(p[1] for p in pairs) / len(pairs)
        win_rate = sum(1 for p in pairs if p[0] > p[1]) / len(pairs)
        return {
            "sample_size": len(pairs),
            "avg_return": avg_return,
            "avg_spy_return": avg_spy_return,
            "win_rate_vs_spy": win_rate,
        }

    return {
        "1d": _window_stats("return_1d", "spy_return_1d"),
        "5d": _window_stats("return_5d", "spy_return_5d"),
        "20d": _window_stats("return_20d", "spy_return_20d"),
    }
