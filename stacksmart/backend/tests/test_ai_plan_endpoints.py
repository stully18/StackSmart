import threading
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app import main
from app.middleware.auth import verify_user_token
from app.services.ai_financial_planner import AIPlanError
from tests.test_ai_financial_planner import _sample_plan

PLAN_ID = UUID("00000000-0000-4000-8000-000000000001")


@pytest.fixture
def planning_client(monkeypatch):
    previous = dict(main.app.dependency_overrides)
    main.app.dependency_overrides[verify_user_token] = lambda: "synthetic-user"
    reserve = Mock(return_value=PLAN_ID)
    complete = Mock()
    release = Mock()
    monkeypatch.setattr(main.plan_service, "start_plan", reserve)
    monkeypatch.setattr(main.plan_service, "complete_plan", complete)
    monkeypatch.setattr(main.plan_service, "fail_plan", release)
    with TestClient(main.app) as client:
        yield client, reserve, complete, release
    main.app.dependency_overrides.clear()
    main.app.dependency_overrides.update(previous)


def test_timeout_returns_cors_json_and_records_the_failure(planning_client, monkeypatch):
    client, reserve, complete, release = planning_client
    def generate(request):
        raise AIPlanError("The AI provider took too long to respond. Please try again shortly.", 504, "timeout")
    monkeypatch.setattr(main.ai_financial_planner, "generate_ai_financial_plan", generate)
    response = client.post("/api/plan/generate", json={"monthly_investment_amount": 300, "risk_tolerance": "moderate"}, headers={"Origin": "https://stacksmart.dev"})
    assert response.status_code == 504
    assert "took too long" in response.json()["detail"]
    assert response.headers["access-control-allow-origin"] == "https://stacksmart.dev"
    reserve.assert_called_once()
    complete.assert_not_called()
    release.assert_called_once_with("synthetic-user", PLAN_ID, "timeout")


def test_unexpected_errors_are_stored_as_a_safe_code(planning_client, monkeypatch):
    client, _reserve, _complete, release = planning_client
    def generate(request):
        raise ValueError("secret financial inputs")
    monkeypatch.setattr(main.ai_financial_planner, "generate_ai_financial_plan", generate)
    response = client.post("/api/plan/generate", json={"monthly_investment_amount": 300, "risk_tolerance": "moderate"})
    assert response.status_code == 500 and "secret" not in response.text
    release.assert_called_once_with("synthetic-user", PLAN_ID, "generation_failed")


def test_generation_runs_off_event_loop_and_persists_once(planning_client, monkeypatch):
    client, reserve, complete, release = planning_client
    threads = {}
    async def signed_in_user():  # async dependencies run on the event loop
        threads["event_loop"] = threading.get_ident()
        return "synthetic-user"
    monkeypatch.setitem(main.app.dependency_overrides, verify_user_token, signed_in_user)
    def record(name):
        return lambda *args: threads.__setitem__(name, threading.get_ident()) or PLAN_ID
    reserve.side_effect = record("reserve")
    complete.side_effect = record("complete")
    def generate(request):
        threads["generation"] = threading.get_ident()
        return _sample_plan()
    monkeypatch.setattr(main.ai_financial_planner, "generate_ai_financial_plan", generate)
    response = client.post("/api/plan/generate", json={"monthly_investment_amount": 300, "risk_tolerance": "moderate"})
    assert response.status_code == 200
    assert response.json()["plan_id"] == str(PLAN_ID)
    event_loop = threads.pop("event_loop")
    assert set(threads) == {"reserve", "generation", "complete"} and event_loop not in threads.values()
    complete.assert_called_once()
    release.assert_not_called()


@pytest.mark.parametrize("origin", [
    "https://stacksmart.dev", "https://www.stacksmart.dev",
    "https://frat-finance.vercel.app",
    "https://stacksmart-shanes-projects-0e41aad5.vercel.app",
    "https://stacksmart-git-main-shanes-projects-0e41aad5.vercel.app",
])
def test_production_origins_can_preflight_authenticated_planning(planning_client, origin):
    client, *_ = planning_client
    response = client.options("/api/plan/generate", headers={
        "Origin": origin, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_unrecognized_origin_is_not_allowed(planning_client):
    client, *_ = planning_client
    response = client.options("/api/plan/generate", headers={
        "Origin": "https://untrusted.example", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    })
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_twelve_generations_are_accepted_without_daily_quota(planning_client,monkeypatch):
    client,reserve,complete,release=planning_client
    monkeypatch.setattr(main.ai_financial_planner,"generate_ai_financial_plan",lambda request:_sample_plan())
    for _ in range(12):
        response=client.post("/api/plan/generate",json={"monthly_investment_amount":300,"risk_tolerance":"moderate"})
        assert response.status_code==200
    assert reserve.call_count==complete.call_count==12
    release.assert_not_called()


def test_status_uses_verified_user_and_unlimited_contract(planning_client,monkeypatch):
    client,*_=planning_client
    status=Mock(return_value={"unlimited":True,"limit":None,"remaining":None,"used_today":False,"used_count":12,"generation":None})
    monkeypatch.setattr(main.plan_service,"get_generation_status",status)
    response=client.get("/api/plan/generate/status")
    assert response.status_code==200 and response.json()["unlimited"] is True
    status.assert_called_once_with("synthetic-user")


@pytest.mark.parametrize("path,method",[("/api/plan/generate","post"),("/api/plan/generate/status","get")])
def test_planning_requires_authentication(monkeypatch,path,method):
    previous=dict(main.app.dependency_overrides)
    main.app.dependency_overrides.pop(verify_user_token,None)
    reserve=Mock()
    monkeypatch.setattr(main.plan_service,"start_plan",reserve)
    try:
        with TestClient(main.app) as client:
            response=client.post(path,json={"monthly_investment_amount":300,"risk_tolerance":"moderate"}) if method=="post" else client.get(path)
        assert response.status_code==401
        reserve.assert_not_called()
    finally:
        main.app.dependency_overrides.clear()
        main.app.dependency_overrides.update(previous)


@pytest.mark.parametrize("loan",[
    {"principal":1e13,"minimum_payment":20,"interest_rate":.05},
    {"principal":1000,"minimum_payment":20,"interest_rate":.05,"loan_name":"x"*121},
])
def test_invalid_nested_planning_loans_return_422(planning_client,loan):
    client,reserve,*_=planning_client
    response=client.post("/api/plan/generate",json={"monthly_investment_amount":500,"loans":[loan]})
    assert response.status_code==422
    reserve.assert_not_called()


def test_nonfinite_nested_loan_is_rejected_before_provider(planning_client):
    # Valid JSON numeric syntax can overflow to infinity in Python. The planning
    # validation handler must reject it without echoing a nonfinite JSON value.
    client,reserve,*_=planning_client
    response=client.post("/api/plan/generate",content='{"monthly_investment_amount":500,"loans":[{"principal":1e309,"minimum_payment":20,"interest_rate":0.05}]}',headers={"Content-Type":"application/json"})
    assert response.status_code==422
    reserve.assert_not_called()


@pytest.mark.parametrize("principal,payment", [(0, 0), (1000, 0)])
def test_simple_screen_rejects_hidden_saved_loan_context(planning_client, monkeypatch, principal, payment):
    client, reserve, complete, release = planning_client
    monkeypatch.setattr(main.ai_financial_planner, "generate_ai_financial_plan", lambda request: _sample_plan())
    response = client.post("/api/plan/generate", json={
        "monthly_investment_amount": 300,
        "risk_tolerance": "moderate",
        "loans": [{"principal": principal, "minimum_payment": payment, "interest_rate": 0.05}],
    })
    assert response.status_code == 422
    reserve.assert_not_called()
    complete.assert_not_called()
    release.assert_not_called()


def test_endpoint_only_supplies_amount_and_risk(planning_client, monkeypatch):
    client, *_ = planning_client
    captured = []
    def generate(request):
        captured.append(request)
        return _sample_plan()
    monkeypatch.setattr(main.ai_financial_planner, "generate_ai_financial_plan", generate)
    response = client.post("/api/plan/generate", json={"monthly_investment_amount": 450, "risk_tolerance": "aggressive"})
    assert response.status_code == 200
    assert captured[0].model_fields_set == {"monthly_investment_amount", "risk_tolerance"}


@pytest.mark.parametrize("payload", [
    {"monthly_investment_amount": 100},
    {"monthly_investment_amount": 0, "risk_tolerance": "moderate"},
    {"monthly_investment_amount": 100, "risk_tolerance": "unknown"},
    {"monthly_investment_amount": 100, "risk_tolerance": "moderate", "notes": "do not forward"},
])
def test_simple_screen_requires_two_valid_inputs(planning_client, payload):
    client, reserve, *_ = planning_client
    assert client.post("/api/plan/generate", json=payload).status_code == 422
    reserve.assert_not_called()


def test_goal_is_optional_trimmed_and_forwarded_without_other_context(planning_client, monkeypatch):
    client, *_ = planning_client
    captured = []
    monkeypatch.setattr(main.ai_financial_planner, "generate_ai_financial_plan", lambda request: captured.append(request) or _sample_plan())
    response = client.post("/api/plan/generate", json={"monthly_investment_amount": 500, "risk_tolerance": "moderate", "goal": "  $40k in 5 years  "})
    assert response.status_code == 200 and captured[0].goal == "$40k in 5 years"
    assert captured[0].loans == [] and captured[0].existing_holdings == []
    assert client.post("/api/plan/generate", json={"monthly_investment_amount": 500, "risk_tolerance": "moderate", "goal": "x" * 501}).status_code == 422
