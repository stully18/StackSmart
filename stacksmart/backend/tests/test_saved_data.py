"""Accounts, profiles, loans, plans and admin totals against the Neon test branch.

Requests go through the real token check and the API's restricted database role.
"""

import asyncio
import threading
import time
from uuid import uuid4

import httpx
import psycopg
import pytest
from anyio import CapacityLimiter

from app import main
from app.models.schemas import SimplePlanRequest
from app.services import account_service, ai_financial_planner, db, fund_price_service, plan_service
from tests.test_ai_financial_planner import _sample_plan

pytestmark = pytest.mark.database

LOAN = {
    "loan_type": "student_loan", "loan_name": "Loan A", "principal": 12000.5, "interest_rate_percent": 6.5,
    "minimum_payment": 150, "term_months": 120, "sort_order": 0,
}
PROFILE = {
    "monthly_budget": 500, "current_savings": 1000, "has_emergency_fund": True, "risk_level": "moderate",
    "goal_code": "wealth_building", "time_horizon_years": 10,
}


@pytest.fixture(autouse=True)
def rule_based_plans_without_live_prices(monkeypatch):
    monkeypatch.setenv("ENABLE_AI_FINANCIAL_PLANS", "false")
    monkeypatch.setattr(
        fund_price_service, "get_prices",
        lambda tickers: {ticker: 612.34 if ticker == "VOO" else None for ticker in tickers},
    )


def _events(owner, user_id):
    rows = owner.execute("SELECT event_type FROM app_events WHERE user_id = %s ORDER BY occurred_at", (user_id,))
    return [row[0] for row in rows]


class TestAccount:
    def test_first_request_creates_the_user_once(self, api, make_user, owner):
        user = api(make_user())
        for _ in range(2):
            response = user.get("/api/me")
            assert response.status_code == 200
            assert response.json() == {"user_id": user.user_id, "username": None, "is_admin": False}
        # Two requests on one UTC day are one visit.
        assert _events(owner, user.user_id) == ["account_created", "daily_visit"]

    def test_failed_housekeeping_does_not_break_the_page(self, api, make_user, owner, monkeypatch):
        user, real_transaction, opened = api(make_user()), db.transaction, []

        def later_ones_fail(user_id=None):
            opened.append(user_id)
            if len(opened) >= 2:  # the visit, then the clean-up of abandoned plans
                raise psycopg.OperationalError("connection lost")
            return real_transaction(user_id)

        monkeypatch.setattr(db, "transaction", later_ones_fail)
        assert user.get("/api/me").status_code == 200
        assert _events(owner, user.user_id) == ["account_created"]

    def test_a_stale_tab_cannot_delete_another_account(self, api, make_user, owner):
        shown, signed_in = api(make_user()), api(make_user())
        for user in (shown, signed_in):
            user.put(f"/api/loans/{uuid4()}", json=LOAN)
        # The tab still shows one account, but the browser's session is now the other one.
        response = signed_in.delete("/api/me", json={"user_id": shown.user_id})
        assert response.status_code == 409 and isinstance(response.json()["detail"], str)
        assert signed_in.delete("/api/me").status_code == 422
        for user in (shown, signed_in):
            assert len(user.get("/api/loans").json()["loans"]) == 1
            assert owner.execute('SELECT count(*) FROM neon_auth."user" WHERE id = %s', (user.user_id,)).fetchone()[0] == 1

    def test_username_is_unique_ignoring_case(self, api, make_user):
        first, second = api(make_user()), api(make_user())
        name = f"T_{uuid4().hex[:12]}"
        assert first.put("/api/me/username", json={"username": name}).json()["username"] == name
        assert first.put("/api/me/username", json={"username": name.lower()}).status_code == 200
        taken = second.put("/api/me/username", json={"username": name.upper()})
        assert taken.status_code == 409 and isinstance(taken.json()["detail"], str)
        assert second.get("/api/me").json()["username"] is None

    def test_delete_removes_data_keeps_events_and_can_be_repeated(self, api, make_user, owner):
        make_user.deleted_in_test = True
        user = api(make_user())
        user.put(f"/api/loans/{uuid4()}", json=LOAN)
        user.put("/api/profile", json=PROFILE)
        user.post("/api/plan/generate", json={"monthly_investment_amount": 100, "risk_tolerance": "moderate"})
        event_ids = [row[0] for row in owner.execute(
            "SELECT event_id FROM app_events WHERE user_id = %s", (user.user_id,))]
        assert event_ids

        assert user.delete_account().json() == {"deleted": True}
        for table in ("users", "loans", "financial_profiles", "plans"):
            count = owner.execute(f"SELECT count(*) FROM {table} WHERE user_id = %s", (user.user_id,)).fetchone()[0]
            assert count == 0, table
        assert owner.execute('SELECT count(*) FROM neon_auth."user" WHERE id = %s', (user.user_id,)).fetchone()[0] == 0
        assert owner.execute(
            "SELECT count(*) FROM app_events WHERE event_id = ANY(%s) AND user_id IS NULL", (event_ids,)
        ).fetchone()[0] == len(event_ids)

        # A repeat succeeds; the unexpired token cannot bring the account back.
        assert user.delete_account().status_code == 200
        assert user.get("/api/me").status_code == 401
        assert user.put(f"/api/loans/{uuid4()}", json=LOAN).status_code == 401
        assert user.post(
            "/api/plan/generate", json={"monthly_investment_amount": 100, "risk_tolerance": "moderate"}
        ).status_code == 401

    def test_failed_delete_changes_nothing_and_can_be_retried(self, api, make_user, monkeypatch):
        make_user.deleted_in_test = True
        user = api(make_user())
        loan_id = uuid4()
        user.put(f"/api/loans/{loan_id}", json=LOAN)
        real_transaction = db.transaction

        class FailsAtTheEnd:
            def __init__(self, user_id):
                self.inner = real_transaction(user_id)

            def __enter__(self):
                return self.inner.__enter__()

            def __exit__(self, *_):
                error = psycopg.OperationalError("connection lost")
                self.inner.__exit__(type(error), error, None)
                raise error

        monkeypatch.setattr(db, "transaction", FailsAtTheEnd)
        assert user.delete_account().status_code == 503
        monkeypatch.setattr(db, "transaction", real_transaction)
        assert [loan["loan_id"] for loan in user.get("/api/loans").json()["loans"]] == [str(loan_id)]
        assert user.delete_account().status_code == 200


class TestProfile:
    def test_round_trip(self, api, make_user):
        user, other = api(make_user()), api(make_user())
        assert set(user.get("/api/profile").json().values()) == {None}
        saved = user.put("/api/profile", json=PROFILE).json()
        assert saved.pop("updated_at") and saved == PROFILE
        assert user.put("/api/profile", json={**PROFILE, "monthly_budget": 650.25}).status_code == 200
        assert user.get("/api/profile").json()["monthly_budget"] == 650.25
        assert set(other.get("/api/profile").json().values()) == {None}

    def test_blank_answers_are_saved_as_null_and_replace_earlier_ones(self, api, make_user, owner):
        user = api(make_user())
        blank = dict.fromkeys(PROFILE)
        partial = {"monthly_budget": 0, "has_emergency_fund": False, "goal_code": None}
        user.put("/api/profile", json=PROFILE)

        saved = user.put("/api/profile", json=partial)
        assert saved.status_code == 200
        body = saved.json()
        assert user.get("/api/profile").json() == body
        # Zero and false are answers, not blanks.
        assert body.pop("updated_at") and body == {**blank, "monthly_budget": 0, "has_emergency_fund": False}
        assert owner.execute(
            "SELECT monthly_budget, current_savings, has_emergency_fund, risk_level, goal_code, time_horizon_years "
            "FROM financial_profiles WHERE user_id = %s", (user.user_id,)
        ).fetchall() == [(0, None, False, None, None, None)]

        cleared = user.put("/api/profile", json={}).json()
        assert cleared.pop("updated_at") and cleared == blank

    def test_first_save_may_be_partly_filled(self, api, make_user):
        user = api(make_user())
        saved = user.put("/api/profile", json={"risk_level": "aggressive"}).json()
        assert saved.pop("updated_at") and saved == {**dict.fromkeys(PROFILE), "risk_level": "aggressive"}


class TestLoans:
    def test_saving_twice_updates_one_row(self, api, make_user, owner):
        user, loan_id = api(make_user()), str(uuid4())
        created = user.put(f"/api/loans/{loan_id}", json=LOAN)
        assert created.status_code == 200
        body = created.json()
        assert body["loan_id"] == loan_id and {key: body[key] for key in LOAN} == LOAN
        assert "inserted" not in body and "user_id" not in body
        updated = user.put(f"/api/loans/{loan_id}", json={**LOAN, "principal": 9000, "term_months": None}).json()
        assert updated["principal"] == 9000 and updated["term_months"] is None
        assert updated["created_at"] == body["created_at"] and updated["updated_at"] > body["updated_at"]
        assert user.get("/api/loans").json() == {"loans": [updated]}
        # The first two share a transaction, and so a timestamp.
        assert sorted(_events(owner, user.user_id)) == ["account_created", "loan_added", "loan_saved"]

    def test_listed_in_sort_order(self, api, make_user):
        user = api(make_user())
        for order, name in [(2, "Last"), (0, "First"), (1, "Middle")]:
            user.put(f"/api/loans/{uuid4()}", json={**LOAN, "loan_name": name, "sort_order": order})
        assert [loan["loan_name"] for loan in user.get("/api/loans").json()["loans"]] == ["First", "Middle", "Last"]

    def test_someone_elses_loan_cannot_be_read_changed_or_deleted(self, api, make_user):
        victim, attacker, loan_id = api(make_user()), api(make_user()), uuid4()
        original = victim.put(f"/api/loans/{loan_id}", json=LOAN).json()
        assert attacker.put(f"/api/loans/{loan_id}", json={**LOAN, "principal": 1}).status_code == 404
        assert attacker.delete(f"/api/loans/{loan_id}").status_code == 404
        assert attacker.get("/api/loans").json() == {"loans": []}
        assert victim.get("/api/loans").json() == {"loans": [original]}

    def test_delete(self, api, make_user):
        user, loan_id = api(make_user()), uuid4()
        user.put(f"/api/loans/{loan_id}", json=LOAN)
        assert user.delete(f"/api/loans/{loan_id}").json() == {"deleted": True}
        assert user.delete(f"/api/loans/{loan_id}").status_code == 404


class TestPlans:
    def _generate(self, user, risk="moderate", **extra):
        return user.post("/api/plan/generate", json={
            "monthly_investment_amount": 500, "risk_tolerance": risk, **extra})

    def test_generated_plan_is_saved_with_its_allocations(self, api, make_user, owner):
        user = api(make_user())
        response = self._generate(user, goal="$40k in 5 years")
        assert response.status_code == 200
        generated = response.json()
        saved = user.get(f"/api/plans/{generated['plan_id']}").json()
        assert saved["status"] == "completed" and saved["ai_model"] is None and saved["completed_at"]
        assert saved["monthly_amount"] == 500 and saved["goal_text"] == "$40k in 5 years"
        expected = {item["ticker"]: (item["percentage"], item["monthly_amount"]) for item in generated["target_allocation"]}
        assert {a["ticker"]: (a["percentage"], a["monthly_amount"]) for a in saved["allocations"]} == expected
        assert all(a["reason"] and a["name"] for a in saved["allocations"])
        # Only the real price is stored; demo prices shown on screen are not.
        prices = {a["ticker"]: a["price_at_recommendation"] for a in saved["allocations"]}
        assert prices.pop("VOO") == 612.34 and set(prices.values()) == {None}
        assert user.get("/api/plans").json() == {"plans": [saved]}
        assert _events(owner, user.user_id)[-2:] == ["report_spawned", "report_generated"]

        status = user.get("/api/plan/generate/status").json()
        assert status["unlimited"] is True and status["used_count"] == 1
        assert set(status["generation"]) == {
            "id", "generated_on", "status", "provider", "model", "created_at", "completed_at"}
        assert status["generation"]["id"] == generated["plan_id"]
        assert status["generation"]["provider"] == "rule_based"

    def test_ai_plan_is_saved_with_its_model(self, api, make_user, monkeypatch):
        plan = _sample_plan().model_copy(update={
            "ai_model": ai_financial_planner.DEFAULT_AI_MODEL, "plan_source": "ai", "reasoning": ["VOO: US core."]})
        monkeypatch.setattr(ai_financial_planner, "generate_ai_financial_plan", lambda request: plan)
        user = api(make_user())
        plan_id = self._generate(user, risk="aggressive").json()["plan_id"]
        saved = user.get(f"/api/plans/{plan_id}").json()
        assert saved["ai_model"] == ai_financial_planner.DEFAULT_AI_MODEL and saved["risk_level"] == "aggressive"
        assert [(a["ticker"], a["percentage"], a["reason"], a["price_at_recommendation"])
                for a in saved["allocations"]] == [("VOO", 100, "US core.", 612.34)]
        generation = user.get("/api/plan/generate/status").json()["generation"]
        assert (generation["provider"], generation["model"]) == ("openrouter", ai_financial_planner.DEFAULT_AI_MODEL)

    def test_failed_ai_plan_stores_only_its_category(self, api, make_user, owner, monkeypatch):
        def fail(request):
            raise ai_financial_planner.AIPlanError("Too slow.", 504, "timeout")
        monkeypatch.setattr(ai_financial_planner, "generate_ai_financial_plan", fail)
        user = api(make_user())
        assert self._generate(user, goal="$40k for a private reason").status_code == 504
        assert user.get("/api/plans").json() == {"plans": []}
        assert owner.execute(
            "SELECT status, error_code, goal_text FROM plans WHERE user_id = %s", (user.user_id,)
        ).fetchall() == [("failed", "timeout", None)]

    @pytest.mark.parametrize("amount", [333.33, 0.01, 0.05, 100.01, 333.335, 1e9])
    @pytest.mark.parametrize("percentages", [
        {"VOO": 60, "VXUS": 20, "BND": 20}, {"VXUS": 33.33, "VOO": 33.34, "BND": 33.33},
        {"SGOV": 12.34567, "VOO": 87.65433}, {"BND": 50, "VOO": 50}, {"VOO": 100},
    ])
    def test_history_matches_the_generated_dollars_to_the_cent(self, api, make_user, monkeypatch, amount, percentages):
        proposed = [ai_financial_planner.ProposedETF(ticker=t, percentage=p, reason="r") for t, p in percentages.items()]
        def generate(request):
            plan = ai_financial_planner._baseline(request)
            ai_financial_planner._apply_allocation(plan, request, proposed)
            return plan
        monkeypatch.setattr(ai_financial_planner, "generate_ai_financial_plan", generate)
        user = api(make_user())
        generated = user.post("/api/plan/generate", json={
            "monthly_investment_amount": amount, "risk_tolerance": "moderate"}).json()
        saved = user.get(f"/api/plans/{generated['plan_id']}").json()
        as_dict = lambda rows: {row["ticker"]: (row["percentage"], row["monthly_amount"]) for row in rows}
        assert as_dict(saved["allocations"]) == as_dict(generated["target_allocation"])
        assert round(sum(row["monthly_amount"] for row in saved["allocations"]), 2) == saved["monthly_amount"]

    def _pending(self, user, owner, age):
        user.get("/api/me")
        request = SimplePlanRequest(monthly_investment_amount=100, risk_tolerance="moderate", goal="private reason")
        plan_id = plan_service.start_plan(user.user_id, request, "model")
        owner.execute("UPDATE plans SET created_at = now() - %s::interval WHERE plan_id = %s", (age, plan_id))
        return plan_id

    def _row(self, owner, plan_id):
        return owner.execute(
            "SELECT status, error_code, goal_text, completed_at IS NOT NULL, "
            "(SELECT count(*) FROM plan_allocations a WHERE a.plan_id = p.plan_id) FROM plans p WHERE plan_id = %s",
            (plan_id,)).fetchone()

    def test_abandoned_plan_is_failed_on_the_users_next_visit(self, api, make_user, owner):
        user, other = api(make_user()), api(make_user())
        abandoned = self._pending(user, owner, "61 minutes")
        running = self._pending(user, owner, "59 minutes")
        others = self._pending(other, owner, "2 hours")
        finished = self._generate(user, goal="kept").json()["plan_id"]
        owner.execute("UPDATE plans SET created_at = now() - interval '2 hours' WHERE plan_id = %s", (finished,))

        assert user.get("/api/me").status_code == 200

        assert self._row(owner, abandoned) == ("failed", "interrupted", None, True, 0)
        assert self._row(owner, running) == ("pending", None, "private reason", False, 0)
        assert self._row(owner, others)[0] == "pending"
        assert self._row(owner, finished)[:3] == ("completed", None, "kept")

    def test_late_finish_leaves_an_expired_plan_failed(self, api, make_user, owner):
        user = api(make_user())
        plan_id = self._pending(user, owner, "2 hours")
        user.get("/api/me")
        expired = self._row(owner, plan_id)
        with pytest.raises(plan_service.PlanNotPendingError):
            plan_service.complete_plan(user.user_id, plan_id, _sample_plan())
        plan_service.fail_plan(user.user_id, plan_id, "generation_failed")
        assert self._row(owner, plan_id) == expired == ("failed", "interrupted", None, True, 0)
        assert user.get("/api/plans").json() == {"plans": []}

    def test_saved_data_stays_fast_while_generations_are_stuck(self, client, make_user, issuer, monkeypatch):
        """More stuck generations than threads: the rest queue, nobody is refused,
        and no database connection is held (the pool here has only two)."""
        db.close_pool()
        monkeypatch.setenv("DATABASE_POOL_SIZE", "2")
        monkeypatch.setattr(main, "AI_GENERATION_THREADS", CapacityLimiter(45))  # above the shared pool's 40
        release, lock, running = threading.Event(), threading.Lock(), []

        def stuck(request):
            with lock:
                running.append(1)
            release.wait(60)
            return _sample_plan()

        monkeypatch.setattr(ai_financial_planner, "generate_ai_financial_plan", stuck)
        busy, other = issuer.headers(make_user()), issuer.headers(make_user())
        body = {"monthly_investment_amount": 100, "risk_tolerance": "moderate"}

        async def scenario():
            transport = httpx.ASGITransport(app=main.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=None) as http:
                generations = [asyncio.create_task(http.post("/api/plan/generate", json=body, headers=busy))
                               for _ in range(55)]
                try:
                    for _ in range(400):
                        if len(running) == 45:
                            break
                        await asyncio.sleep(0.1)
                    stuck_count, times = len(running), {}
                    for path in ("/api/me", "/api/loans", "/api/profile", "/api/plans"):
                        for headers in (busy, other):
                            started = time.monotonic()
                            response = await asyncio.wait_for(http.get(path, headers=headers), 10)
                            assert response.status_code == 200
                            times[path] = max(times.get(path, 0), time.monotonic() - started)
                    still_stuck = len(running)
                finally:
                    release.set()
                return stuck_count, still_stuck, times, await asyncio.gather(*generations)

        try:
            stuck_count, still_stuck, times, responses = asyncio.run(scenario())
        finally:
            db.close_pool()
        print("slowest seconds while stuck:", {path: round(value, 2) for path, value in times.items()})
        assert stuck_count == still_stuck == 45
        assert max(times.values()) < 3
        assert [response.status_code for response in responses] == [200] * 55

    def test_savings_plan_is_one_hysa_row(self, api, make_user):
        user = api(make_user())
        plan_id = self._generate(user, risk="conservative").json()["plan_id"]
        allocations = user.get(f"/api/plans/{plan_id}").json()["allocations"]
        assert [(a["ticker"], a["percentage"], a["monthly_amount"]) for a in allocations] == [("HYSA", 100, 500)]
        assert allocations[0]["price_at_recommendation"] is None

    def test_plan_and_allocations_are_saved_together_or_not_at_all(self, api, make_user, owner, monkeypatch):
        user = api(make_user())
        # The second row breaks a foreign key after the plan and first row were written.
        monkeypatch.setattr(plan_service, "_allocations", lambda plan: [
            {"ticker": "VOO", "percentage": 50, "price": None, "reason": "ok"},
            {"ticker": "NOSUCH", "percentage": 50, "price": None, "reason": "bad"},
        ])
        assert self._generate(user).status_code == 500
        assert user.get("/api/plans").json() == {"plans": []}
        rows = owner.execute(
            "SELECT status, error_code, (SELECT count(*) FROM plan_allocations a WHERE a.plan_id = p.plan_id) "
            "FROM plans p WHERE user_id = %s", (user.user_id,)).fetchall()
        assert rows == [("failed", "generation_failed", 0)]

    def test_other_users_plans_are_hidden(self, api, make_user):
        victim, attacker = api(make_user()), api(make_user())
        plan_id = self._generate(victim).json()["plan_id"]
        assert attacker.get(f"/api/plans/{plan_id}").status_code == 404
        assert attacker.delete(f"/api/plans/{plan_id}").status_code == 404
        assert attacker.get("/api/plans").json() == {"plans": []}
        assert victim.delete(f"/api/plans/{plan_id}").status_code == 200
        assert victim.get(f"/api/plans/{plan_id}").status_code == 404

    def test_there_is_no_generation_quota(self, api, make_user):
        user = api(make_user())
        assert [self._generate(user, risk="conservative").status_code for _ in range(12)] == [200] * 12
        assert user.get("/api/plan/generate/status").json()["used_count"] == 12


class TestEventsFeedbackAndAdmin:
    def test_events_and_feedback(self, api, make_user, owner):
        user = api(make_user())
        assert user.post("/api/events", json={"event_type": "sign_in"}).status_code == 201
        assert user.post("/api/feedback", json={"source": "debt_optimizer", "reaction": "useful"}).status_code == 201
        # The first two share a transaction, and so a timestamp.
        assert sorted(_events(owner, user.user_id)) == ["account_created", "feedback_submitted", "sign_in"]
        assert owner.execute(
            "SELECT source, reaction FROM feedback WHERE user_id = %s", (user.user_id,)
        ).fetchall() == [("debt_optimizer", "useful")]

    def test_admin_stats_refuse_everyone_but_verified_admins(self, api, make_user, issuer, client):
        normal = make_user()
        assert api(normal).get("/api/admin/stats").status_code == 403
        assert api(make_user(role="admin", verified=False)).get("/api/admin/stats").status_code == 403
        # A role claim in the token is not enough.
        assert client.get("/api/admin/stats", headers=issuer.headers(normal, role="admin")).status_code == 403

    def test_admin_sees_totals_and_loses_access_at_once(self, api, make_user, owner):
        admin = api(make_user(role="admin"))
        assert admin.get("/api/me").json()["is_admin"] is True
        response = admin.get("/api/admin/stats")
        assert response.status_code == 200
        assert response.json()["total_users"] >= 1 and "example.com" not in response.text
        owner.execute('UPDATE neon_auth."user" SET role = %s WHERE id = %s', ("user", admin.user_id))
        assert admin.get("/api/admin/stats").status_code == 403


class TestIsolation:
    def test_user_setting_does_not_leak_between_pooled_transactions(self, make_user, monkeypatch):
        db.close_pool()
        monkeypatch.setenv("DATABASE_POOL_SIZE", "1")
        user_id = make_user()
        try:
            account_service.get_me(user_id)
            with db.transaction() as conn:
                assert conn.execute("SELECT current_app_user_id() AS id").fetchone()["id"] is None
                assert conn.execute("SELECT count(*) AS n FROM users").fetchone()["n"] == 0
            with pytest.raises(RuntimeError):
                with db.transaction(user_id):
                    raise RuntimeError("rolled back")
            with db.transaction() as conn:
                assert conn.execute("SELECT current_app_user_id() AS id").fetchone()["id"] is None
        finally:
            db.close_pool()

    def test_row_level_security_limits_queries_that_forget_the_user_filter(self, api, make_user):
        victim, attacker = api(make_user()), make_user()
        victim.put(f"/api/loans/{uuid4()}", json=LOAN)
        with db.transaction(attacker) as conn:
            assert conn.execute("SELECT count(*) AS n FROM loans").fetchone()["n"] == 0
            assert conn.execute("UPDATE loans SET principal = 1").rowcount == 0
            assert conn.execute("DELETE FROM loans").rowcount == 0
