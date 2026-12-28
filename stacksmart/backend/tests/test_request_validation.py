"""Bad input on the saved-data routes is refused before any database work."""

from uuid import uuid4

import psycopg
import pytest

from app.models.schemas import FinancialProfileInput
from app.services import loan_service

LOAN = {"loan_type": "other", "loan_name": "A", "principal": 1, "interest_rate_percent": 5, "minimum_payment": 1}
PROFILE = {"monthly_budget": 1, "current_savings": 1, "has_emergency_fund": False, "risk_level": "moderate",
           "goal_code": "debt_freedom", "time_horizon_years": 5}


@pytest.mark.parametrize("method,path,body", [
    ("put", "/api/me/username", {"username": "ab"}),
    ("put", "/api/me/username", {"username": "x" * 21}),
    ("put", "/api/me/username", {"username": "has space"}),
    ("put", "/api/me/username", {"username": "a@example.com"}),
    ("put", "/api/me/username", {}),
    ("put", "/api/profile", {**PROFILE, "monthly_budget": -1}),
    ("put", "/api/profile", {**PROFILE, "risk_level": "reckless"}),
    # Blank answers are fine, but the ones given are still checked.
    ("put", "/api/profile", {"current_savings": -1}),
    ("put", "/api/profile", {"monthly_budget": None, "time_horizon_years": 51}),
    ("put", "/api/profile", {"time_horizon_years": 0}),
    ("put", "/api/profile", {"goal_code": ""}),
    ("put", "/api/profile", {**PROFILE, "user_id": str(uuid4())}),
    ("put", f"/api/loans/{uuid4()}", {**LOAN, "loan_type": "mortgage"}),
    ("put", f"/api/loans/{uuid4()}", {**LOAN, "loan_name": "   "}),
    ("put", f"/api/loans/{uuid4()}", {**LOAN, "loan_name": "a\x00b"}),
    ("put", f"/api/loans/{uuid4()}", {**LOAN, "interest_rate_percent": 101}),
    ("put", f"/api/loans/{uuid4()}", {**LOAN, "user_id": str(uuid4())}),
    ("put", "/api/loans/not-a-uuid", LOAN),
    ("delete", "/api/me", None),
    ("delete", "/api/me", {}),
    ("delete", "/api/me", {"user_id": "not-a-uuid"}),
    ("post", "/api/events", {"event_type": "account_created"}),
    ("post", "/api/events", {"event_type": "daily_visit"}),
    ("post", "/api/events", {"event_type": "sign_in", "metadata": {"email": "a@example.com"}}),
    ("post", "/api/feedback", {"source": "x", "reaction": "love"}),
])
def test_invalid_input_gets_one_sentence_that_does_not_echo_values(client, issuer, method, path, body):
    response = client.request(method.upper(), path, json=body, headers=issuer.headers())
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, str) and "example.com" not in detail


@pytest.mark.parametrize("body", [{}, dict.fromkeys(PROFILE), {"monthly_budget": 250}, PROFILE])
def test_profile_accepts_blank_answers(body):
    assert FinancialProfileInput(**body).model_dump(mode="json") == {**dict.fromkeys(PROFILE), **body}


@pytest.mark.parametrize("error,status", [
    (psycopg.OperationalError("host secret"), 503),
    (psycopg.errors.CheckViolation("row 12345"), 500),
    # A missing table grant must not look like "someone else's loan".
    (psycopg.errors.InsufficientPrivilege("permission denied for table loans"), 500),
])
def test_database_errors_are_safe_json_with_cors(client, issuer, monkeypatch, error, status):
    def fail(*_args):
        raise error
    monkeypatch.setattr(loan_service, "list_loans", fail)
    response = client.get("/api/loans", headers={**issuer.headers(), "Origin": "https://stacksmart.dev"})
    assert response.status_code == status
    assert str(error) not in response.text
    assert response.headers["access-control-allow-origin"] == "https://stacksmart.dev"


def test_put_is_allowed_by_cors(client):
    response = client.options("/api/profile", headers={
        "Origin": "https://stacksmart.dev", "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type"})
    assert response.status_code == 200 and "PUT" in response.headers["access-control-allow-methods"]
