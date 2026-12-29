"""The routes Vercel's scheduler calls, and the schedule file that names them."""

import json
from pathlib import Path

import pytest

from app import main
from app.jobs import eod_backfill_job, morning_pick_job

MORNING, BACKFILL = "/api/jobs/morning-pick", "/api/jobs/eod-backfill"
SECRET = "test-scheduler-secret"
HEADERS = {"Authorization": f"Bearer {SECRET}"}


@pytest.fixture(autouse=True)
def jobs(monkeypatch):
    calls = []
    monkeypatch.setenv("CRON_SECRET", SECRET)
    monkeypatch.setattr(morning_pick_job, "run", lambda: calls.append("morning") or {"ticker": "AAPL"})
    monkeypatch.setattr(eod_backfill_job, "run", lambda: calls.append("backfill") or 3)
    return calls


@pytest.mark.parametrize("path", [MORNING, BACKFILL])
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer "},
                                     {"Authorization": SECRET}, {"Authorization": b"Bearer \xff"}])
def test_only_the_scheduler_can_start_a_job(client, jobs, path, headers):
    assert client.get(path, headers=headers).status_code == 401
    assert jobs == []


@pytest.mark.parametrize("value", [None, ""])
def test_a_missing_secret_refuses_everyone(client, jobs, monkeypatch, value):
    monkeypatch.delenv("CRON_SECRET") if value is None else monkeypatch.setenv("CRON_SECRET", value)
    for sent in ("Bearer ", "Bearer None", f"Bearer {SECRET}"):
        assert client.get(MORNING, headers={"Authorization": sent}).status_code == 401
    assert jobs == []


def test_the_scheduler_runs_each_job(client, jobs):
    assert client.get(MORNING, headers=HEADERS).json() == {"ran": True}
    assert client.get(BACKFILL, headers=HEADERS).json() == {"picks_updated": 3}
    assert jobs == ["morning", "backfill"]


def test_a_skipped_morning_is_not_a_failure(client, monkeypatch):
    monkeypatch.setattr(morning_pick_job, "run", lambda: None)
    response = client.get(MORNING, headers=HEADERS)
    assert (response.status_code, response.json()) == (200, {"ran": False})


def test_a_failed_morning_is_reported_as_a_failure(client, monkeypatch):
    def fail():
        raise morning_pick_job.MorningPickJobError("provider detail")
    monkeypatch.setattr(morning_pick_job, "run", fail)
    response = client.get(MORNING, headers=HEADERS)
    assert response.status_code == 500 and "provider detail" not in response.text


def test_every_schedule_points_at_a_job_route():
    schedules = json.loads((Path(__file__).parent.parent / "vercel.json").read_text())["schedules"].values()
    routes = {route.path for route in main.app.routes if "GET" in (getattr(route, "methods", None) or ())}
    assert {s["path"] for s in schedules} == {MORNING, BACKFILL} <= routes
    assert all(s["timezone"] == "America/New_York" and s["requestMethod"] == "GET" for s in schedules)
