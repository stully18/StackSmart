"""Unit tests for the Postgres-backed TTL cache wrapper."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.services import db, market_data_cache_service as cache_service


class _FakeDatabase:
    """Stands in for db.transaction: one optional cached row, recorded writes."""

    def __init__(self, row=None, fail_reads=False, fail_writes=False):
        self.row = row
        self.fail_reads = fail_reads
        self.fail_writes = fail_writes
        self.writes = []

    @contextmanager
    def transaction(self, user_id=None):
        yield self

    def execute(self, query, params):
        if query.strip().startswith("SELECT"):
            if self.fail_reads:
                raise ConnectionError("connection refused")
        else:
            if self.fail_writes:
                raise ConnectionError("write failed")
            self.writes.append(params)
        return self

    def fetchone(self):
        return self.row


@pytest.fixture
def use_database(monkeypatch):
    def use(**kwargs):
        fake = _FakeDatabase(**kwargs)
        monkeypatch.setattr(db, "transaction", fake.transaction)
        return fake
    return use


def _row(age, value="cached"):
    return {"response": {"value": value}, "fetched_at": datetime.now(timezone.utc) - age, "ttl_seconds": 3600}


class TestGetCachedOrFetch:
    def test_cache_miss_calls_fetch_and_stores(self, use_database):
        database = use_database()
        assert cache_service.get_cached_or_fetch("alpha_vantage", "key1", 3600, lambda: {"value": 42}) == {"value": 42}
        [(provider, key, response, _fetched_at, ttl)] = database.writes
        assert (provider, key, response.obj, ttl) == ("alpha_vantage", "key1", {"value": 42}, 3600)

    def test_fresh_cache_hit_skips_fetch(self, use_database):
        database = use_database(row=_row(timedelta(0)))
        result = cache_service.get_cached_or_fetch("yfinance", "key2", 3600, lambda: pytest.fail("should not fetch"))
        assert result == {"value": "cached"} and database.writes == []

    def test_expired_cache_refetches(self, use_database):
        database = use_database(row=_row(timedelta(hours=2)))
        assert cache_service.get_cached_or_fetch("yfinance", "key3", 3600, lambda: {"value": "new"}) == {"value": "new"}
        assert len(database.writes) == 1

    def test_force_refresh_ignores_a_fresh_row(self, use_database):
        database = use_database(row=_row(timedelta(0)))
        result = cache_service.get_cached_or_fetch("yfinance", "k", 3600, lambda: {"value": "new"}, force_refresh=True)
        assert result == {"value": "new"} and len(database.writes) == 1

    def test_read_failure_falls_back_to_fetch(self, use_database):
        use_database(fail_reads=True)
        assert cache_service.get_cached_or_fetch("alpha_vantage", "key4", 3600, lambda: {"value": 1}) == {"value": 1}

    def test_write_failure_still_returns_fetched_result(self, use_database):
        use_database(fail_writes=True)
        assert cache_service.get_cached_or_fetch("alpha_vantage", "key5", 3600, lambda: {"value": 1}) == {"value": 1}

    def test_fetch_fn_failure_propagates_and_is_not_cached(self, use_database):
        database = use_database()

        def failing_fetch():
            raise ValueError("upstream API failed")

        with pytest.raises(ValueError):
            cache_service.get_cached_or_fetch("alpha_vantage", "key6", 3600, failing_fetch)
        assert database.writes == []


@pytest.mark.database
def test_cache_round_trip_on_the_real_table(owner):
    key = f"test_{uuid4()}"
    values = iter([{"value": 1}, {"value": 2}, {"value": 3}])
    fetch = lambda **kwargs: cache_service.get_cached_or_fetch("test", key, 3600, lambda: next(values), **kwargs)
    try:
        assert fetch() == {"value": 1}
        assert fetch() == {"value": 1}
        assert fetch(force_refresh=True) == {"value": 2}
        assert fetch() == {"value": 2}
        owner.execute("UPDATE market_data_cache SET fetched_at = now() - interval '2 hours' WHERE cache_key = %s", (key,))
        assert fetch() == {"value": 3}
        count = owner.execute("SELECT count(*) FROM market_data_cache WHERE cache_key = %s", (key,)).fetchone()[0]
        assert count == 1
    finally:
        owner.execute("DELETE FROM market_data_cache WHERE cache_key = %s", (key,))
