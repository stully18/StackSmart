"""Unit tests for the Stock of the Day performance summary.

The queries themselves are covered in test_stock_jobs_database.py."""

import pytest

from app.services import stock_of_the_day_query_service as query_service


class TestGetPerformanceSummary:
    def test_computes_window_stats(self):
        records = [
            {"return_1d": 0.02, "spy_return_1d": 0.01, "return_5d": None, "spy_return_5d": None,
             "return_20d": None, "spy_return_20d": None},
            {"return_1d": -0.01, "spy_return_1d": 0.005, "return_5d": 0.03, "spy_return_5d": 0.02,
             "return_20d": None, "spy_return_20d": None},
        ]

        summary = query_service.get_performance_summary(records)

        assert summary["1d"]["sample_size"] == 2
        assert summary["1d"]["win_rate_vs_spy"] == pytest.approx(0.5)
        assert summary["5d"]["sample_size"] == 1
        assert summary["5d"]["win_rate_vs_spy"] == pytest.approx(1.0)
        assert summary["20d"] is None

    def test_empty_records_returns_all_none(self):
        summary = query_service.get_performance_summary([])

        assert summary == {"1d": None, "5d": None, "20d": None}
