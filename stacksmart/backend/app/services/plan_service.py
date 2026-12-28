"""Plan generation records and plan history. There is no generation quota."""

from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from psycopg import Connection

from app.models.schemas import PersonalizedPlanResult, SimplePlanRequest
from app.services import db, fund_price_service
from app.services.account_service import ensure_user, record_event

SAVINGS_TICKER = "HYSA"
HISTORY_LIMIT = 100
# A generation normally ends within about 75 seconds of its row being created.
ABANDONED_AFTER = timedelta(hours=1)
PLAN_COLUMNS = (
    "plan_id, risk_level, monthly_amount, goal_text, status, ai_model, error_code, created_at, completed_at"
)


class PlanNotPendingError(RuntimeError):
    """The plan was deleted or already finished while it was being generated."""


def start_plan(user_id: str, request: SimplePlanRequest, model: str) -> UUID:
    """Record a generation attempt and return its ID."""
    with db.transaction(user_id) as conn:
        ensure_user(conn, user_id)
        row = conn.execute(
            """
            INSERT INTO plans (user_id, risk_level, monthly_amount, goal_text, ai_model)
            VALUES (%s, %s, %s, %s, %s) RETURNING plan_id
            """,
            (user_id, request.risk_tolerance.value, request.monthly_investment_amount, request.goal, model),
        ).fetchone()
        record_event(conn, user_id, "report_spawned")
    return row["plan_id"]


def _allocations(plan: PersonalizedPlanResult) -> List[Dict[str, Any]]:
    if plan.savings_recommendation:
        return [{"ticker": SAVINGS_TICKER, "percentage": 100, "price": None,
                 "reason": plan.savings_recommendation.reason}]
    # The planner writes each fund's reason as "TICKER: reason".
    reasons = dict(line.split(": ", 1) for line in plan.reasoning if ": " in line)
    prices = fund_price_service.get_prices([item.ticker for item in plan.target_allocation])
    return [
        {"ticker": item.ticker, "percentage": item.percentage, "price": prices[item.ticker],
         "reason": reasons.get(item.ticker)}
        for item in plan.target_allocation
    ]


def complete_plan(user_id: str, plan_id: UUID, plan: PersonalizedPlanResult) -> None:
    """Save the finished plan and its allocations together, or neither."""
    allocations = _allocations(plan)  # may call the price provider, so keep it outside the transaction
    with db.transaction(user_id) as conn:
        updated = conn.execute(
            """
            UPDATE plans SET status = 'completed', ai_model = %s, completed_at = now()
            WHERE plan_id = %s AND user_id = %s AND status = 'pending'
            """,
            (plan.ai_model, plan_id, user_id),
        ).rowcount
        if updated != 1:
            raise PlanNotPendingError()
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO plan_allocations (plan_id, ticker, percentage, reason, price_at_recommendation)
                VALUES (%(plan_id)s, %(ticker)s, %(percentage)s, %(reason)s, %(price)s)
                """,
                [{**allocation, "plan_id": plan_id} for allocation in allocations],
            )
        record_event(conn, user_id, "report_generated")


def fail_plan(user_id: str, plan_id: UUID, error_code: str) -> None:
    """`error_code` must be a known category, never exception text, which could hold user data.
    The goal is the user's own words and a failed plan has no use for it, so it is erased."""
    with db.transaction(user_id) as conn:
        conn.execute(
            """
            UPDATE plans SET status = 'failed', error_code = %s, goal_text = NULL, completed_at = now()
            WHERE plan_id = %s AND user_id = %s AND status = 'pending'
            """,
            (error_code, plan_id, user_id),
        )


def expire_abandoned_plans(user_id: str) -> None:
    """Fail this user's plans that were cut off by a server stop, and erase their
    goals. Never raises: it runs alongside /api/me.

    If a generation somehow finishes after this, complete_plan and fail_plan
    find no pending row and change nothing, so the plan stays failed."""
    try:
        with db.transaction(user_id) as conn:
            conn.execute(
                """
                UPDATE plans SET status = 'failed', error_code = 'interrupted', goal_text = NULL, completed_at = now()
                WHERE user_id = %s AND status = 'pending' AND created_at < now() - %s
                """,
                (user_id, ABANDONED_AFTER),
            )
    except Exception as e:
        print(f"[WARN] Abandoned plans not cleaned up: {type(e).__name__}")


def get_generation_status(user_id: str) -> Dict[str, Any]:
    """Today's (UTC) generation count and latest record for this user."""
    today = datetime.now(timezone.utc).date()
    with db.transaction(user_id) as conn:
        row = conn.execute(
            """
            SELECT plan_id, status, ai_model, created_at, completed_at, count(*) OVER () AS used_count
            FROM plans
            WHERE user_id = %s AND created_at >= %s AND status IN ('pending', 'completed')
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id, datetime.combine(today, time.min, timezone.utc)),
        ).fetchone()
    return {
        "unlimited": True, "limit": None, "remaining": None, "used_today": False,
        "used_count": row["used_count"] if row else 0,
        "generation": {
            "id": row["plan_id"],
            "generated_on": today.isoformat(),
            "status": row["status"],
            "provider": "openrouter" if row["ai_model"] else "rule_based",
            "model": row["ai_model"] or "rule_based",
            "created_at": row["created_at"],
            "completed_at": row["completed_at"],
        } if row else None,
    }


def _with_allocations(conn: Connection, plans: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_plan: Dict[UUID, List[Dict[str, Any]]] = {plan["plan_id"]: [] for plan in plans}
    rows = conn.execute(
        """
        SELECT plan_id, ticker, name, category, percentage, monthly_amount, reason, price_at_recommendation
        FROM plan_allocation_details WHERE plan_id = ANY(%s) ORDER BY percentage DESC, ticker
        """,
        (list(by_plan),),
    )
    for row in rows:
        by_plan[row["plan_id"]].append(row)
    return [{**plan, "allocations": by_plan[plan["plan_id"]]} for plan in plans]


def list_plans(user_id: str) -> List[Dict[str, Any]]:
    """Finished plans, newest first."""
    with db.transaction(user_id) as conn:
        plans = conn.execute(
            f"""
            SELECT {PLAN_COLUMNS} FROM plans WHERE user_id = %s AND status = 'completed'
            ORDER BY created_at DESC LIMIT %s
            """,
            (user_id, HISTORY_LIMIT),
        ).fetchall()
        return _with_allocations(conn, plans)


def get_plan(user_id: str, plan_id: UUID) -> Optional[Dict[str, Any]]:
    with db.transaction(user_id) as conn:
        plan = conn.execute(
            f"SELECT {PLAN_COLUMNS} FROM plans WHERE plan_id = %s AND user_id = %s AND status = 'completed'",
            (plan_id, user_id),
        ).fetchone()
        return _with_allocations(conn, [plan])[0] if plan else None


def delete_plan(user_id: str, plan_id: UUID) -> bool:
    with db.transaction(user_id) as conn:
        return bool(conn.execute(
            "DELETE FROM plans WHERE plan_id = %s AND user_id = %s", (plan_id, user_id)
        ).rowcount)
