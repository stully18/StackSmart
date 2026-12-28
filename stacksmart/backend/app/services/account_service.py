"""The signed-in user's account, financial profile, events and feedback."""

from typing import Any, Dict, Optional

from psycopg import Connection, errors

from app.models.schemas import FeedbackRequest, FinancialProfileInput
from app.services import db

PROFILE_COLUMNS = (
    "monthly_budget, current_savings, has_emergency_fund, risk_level, goal_code, time_horizon_years, updated_at"
)


class UsernameTakenError(Exception):
    pass


class AccountGoneError(Exception):
    """The token is still valid but its account has been deleted."""


def record_event(conn: Connection, user_id: str, event_type: str) -> None:
    """Add a usage event. Events hold a type and a time only, never personal data."""
    conn.execute("INSERT INTO app_events (user_id, event_type) VALUES (%s, %s)", (user_id, event_type))


def ensure_user(conn: Connection, user_id: str) -> None:
    """Create the app's row for a Neon Auth user on first use."""
    try:
        created = conn.execute(
            "INSERT INTO users (user_id) VALUES (%s) ON CONFLICT (user_id) DO NOTHING", (user_id,)
        ).rowcount
    except errors.ForeignKeyViolation:
        raise AccountGoneError() from None
    if created:
        record_event(conn, user_id, "account_created")


def get_me(user_id: str) -> Dict[str, Any]:
    with db.transaction(user_id) as conn:
        ensure_user(conn, user_id)
        me = _me(conn, user_id)
    _record_daily_visit(user_id)
    return me


def _record_daily_visit(user_id: str) -> None:
    """Count this user as active today. A unique index keeps one visit per user
    per UTC day. Runs in its own transaction: losing a visit must not break /api/me."""
    try:
        with db.transaction(user_id) as conn:
            conn.execute(
                "INSERT INTO app_events (user_id, event_type) VALUES (%s, 'daily_visit') ON CONFLICT DO NOTHING",
                (user_id,),
            )
    except Exception as e:
        print(f"[WARN] Daily visit not recorded: {type(e).__name__}")


def _me(conn: Connection, user_id: str) -> Dict[str, Any]:
    row = conn.execute("SELECT username FROM users WHERE user_id = %s", (user_id,)).fetchone()
    return {"user_id": user_id, "username": row["username"], "is_admin": _is_admin(conn)}


def set_username(user_id: str, username: str) -> Dict[str, Any]:
    try:
        with db.transaction(user_id) as conn:
            ensure_user(conn, user_id)
            conn.execute("UPDATE users SET username = %s WHERE user_id = %s", (username, user_id))
            return _me(conn, user_id)
    except errors.UniqueViolation:
        raise UsernameTakenError() from None


def get_profile(user_id: str) -> Dict[str, Any]:
    with db.transaction(user_id) as conn:
        row = conn.execute(
            f"SELECT {PROFILE_COLUMNS} FROM financial_profiles WHERE user_id = %s", (user_id,)
        ).fetchone()
    return row or {}


def save_profile(user_id: str, profile: FinancialProfileInput) -> Dict[str, Any]:
    with db.transaction(user_id) as conn:
        ensure_user(conn, user_id)
        return conn.execute(
            f"""
            INSERT INTO financial_profiles
                (user_id, monthly_budget, current_savings, has_emergency_fund, risk_level, goal_code, time_horizon_years)
            VALUES (%(user_id)s, %(monthly_budget)s, %(current_savings)s, %(has_emergency_fund)s,
                    %(risk_level)s, %(goal_code)s, %(time_horizon_years)s)
            ON CONFLICT (user_id) DO UPDATE SET
                monthly_budget = excluded.monthly_budget,
                current_savings = excluded.current_savings,
                has_emergency_fund = excluded.has_emergency_fund,
                risk_level = excluded.risk_level,
                goal_code = excluded.goal_code,
                time_horizon_years = excluded.time_horizon_years
            RETURNING {PROFILE_COLUMNS}
            """,
            {**profile.model_dump(mode="json"), "user_id": user_id},
        ).fetchone()


def log_event(user_id: str, event_type: str) -> None:
    with db.transaction(user_id) as conn:
        ensure_user(conn, user_id)
        record_event(conn, user_id, event_type)


def save_feedback(user_id: str, feedback: FeedbackRequest) -> None:
    with db.transaction(user_id) as conn:
        ensure_user(conn, user_id)
        # No RETURNING: the API role may add feedback and events but not read them back.
        conn.execute(
            "INSERT INTO feedback (user_id, source, reaction) VALUES (%s, %s, %s)",
            (user_id, feedback.source, feedback.reaction),
        )
        record_event(conn, user_id, "feedback_submitted")


def delete_account(user_id: str) -> None:
    """Delete the Neon Auth user. Foreign keys remove their sessions and app data
    and unlink their events, all in one transaction, so a failure changes nothing
    and a repeated call after success is harmless."""
    with db.transaction(user_id) as conn:
        conn.execute("SELECT delete_current_account()")


def _is_admin(conn: Connection) -> bool:
    """Read the role from Neon Auth, not the token, so revoking it is immediate."""
    return conn.execute("SELECT current_user_is_admin() AS is_admin").fetchone()["is_admin"]


def get_admin_stats(user_id: str) -> Optional[Dict[str, Any]]:
    """Site totals, or None when the user is not an admin."""
    with db.transaction(user_id) as conn:
        if not _is_admin(conn):
            return None
        return conn.execute("SELECT admin_stats() AS stats").fetchone()["stats"]
