"""Postgres-backed TTL cache for external market data API calls.

No Redis in this infra, so `market_data_cache` (migrations/neon/003) stands in
for it. Wraps rate-limited/expensive calls (Alpha Vantage news sentiment,
yfinance analyst data) so the daily Stock of the Day run doesn't re-fetch
the same ticker more often than its TTL allows.
"""

from datetime import datetime, timezone
from typing import Any, Callable

from psycopg.types.json import Jsonb

from app.services import db


def get_cached_or_fetch(
    provider: str,
    cache_key: str,
    ttl_seconds: int,
    fetch_fn: Callable[[], Any],
    force_refresh: bool = False,
) -> Any:
    """Return the cached `response` for (provider, cache_key) if still within
    its TTL; otherwise call `fetch_fn`, store the result, and return it.

    `fetch_fn`'s return value must be JSON-serializable (it's written to a
    JSONB column as-is).

    Fails open, not closed: a database read error is treated as a cache miss
    (falls through to `fetch_fn`) rather than aborting, and a database write
    error is logged but does not discard an already-successful `fetch_fn`
    result. `fetch_fn` itself is never caught here — if it raises, that's a
    real failure and must propagate so the caller doesn't treat it as valid
    data.

    `force_refresh=True` skips the read entirely and always calls `fetch_fn`
    (still writing the result to cache). Needed by callers where the daily
    TTL isn't the right freshness signal — e.g. the EOD backfill job needs
    the post-close bar even though the morning job already populated this
    same (provider, cache_key) earlier today, well within its 24h TTL.
    """
    if not force_refresh:
        try:
            with db.transaction() as conn:
                row = conn.execute(
                    """
                    SELECT response, fetched_at, ttl_seconds FROM market_data_cache
                    WHERE provider = %s AND cache_key = %s
                    """,
                    (provider, cache_key),
                ).fetchone()
            if row is not None:
                age_seconds = (datetime.now(timezone.utc) - row["fetched_at"]).total_seconds()
                if age_seconds < row["ttl_seconds"]:
                    return row["response"]
        except Exception as e:
            print(f"[ERROR] Cache read failed for {provider}/{cache_key}, falling back to fetch: {type(e).__name__}")

    fresh = fetch_fn()

    try:
        with db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO market_data_cache (provider, cache_key, response, fetched_at, ttl_seconds)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (provider, cache_key) DO UPDATE SET
                    response = excluded.response,
                    fetched_at = excluded.fetched_at,
                    ttl_seconds = excluded.ttl_seconds
                """,
                (provider, cache_key, Jsonb(fresh), datetime.now(timezone.utc), ttl_seconds),
            )
    except Exception as e:
        print(f"[ERROR] Cache write failed for {provider}/{cache_key}, returning fetched result uncached: {type(e).__name__}")

    return fresh
