"""Saved loans, one row per loan. The browser creates `loan_id`, so a retried
save updates the same row instead of adding a duplicate."""

from typing import Any, Dict, List, Optional
from uuid import UUID

from psycopg import errors

from app.models.schemas import SavedLoanInput
from app.services import db
from app.services.account_service import ensure_user, record_event

LOAN_COLUMNS = (
    "loan_id, loan_type, loan_name, principal, interest_rate_percent, minimum_payment, "
    "term_months, sort_order, created_at, updated_at"
)


def list_loans(user_id: str) -> List[Dict[str, Any]]:
    with db.transaction(user_id) as conn:
        return conn.execute(
            f"SELECT {LOAN_COLUMNS} FROM loans WHERE user_id = %s ORDER BY sort_order, created_at, loan_id",
            (user_id,),
        ).fetchall()


def save_loan(user_id: str, loan_id: UUID, loan: SavedLoanInput) -> Optional[Dict[str, Any]]:
    """Insert or update one loan. Returns None when the ID belongs to someone else."""
    try:
        with db.transaction(user_id) as conn:
            ensure_user(conn, user_id)
            row = conn.execute(
                f"""
                INSERT INTO loans (loan_id, user_id, loan_type, loan_name, principal, interest_rate_percent,
                                   minimum_payment, term_months, sort_order)
                VALUES (%(loan_id)s, %(user_id)s, %(loan_type)s, %(loan_name)s, %(principal)s,
                        %(interest_rate_percent)s, %(minimum_payment)s, %(term_months)s, %(sort_order)s)
                ON CONFLICT (loan_id) DO UPDATE SET
                    loan_type = excluded.loan_type,
                    loan_name = excluded.loan_name,
                    principal = excluded.principal,
                    interest_rate_percent = excluded.interest_rate_percent,
                    minimum_payment = excluded.minimum_payment,
                    term_months = excluded.term_months,
                    sort_order = excluded.sort_order
                WHERE loans.user_id = %(user_id)s
                RETURNING {LOAN_COLUMNS}, (xmax = 0) AS inserted
                """,
                {**loan.model_dump(mode="json"), "loan_id": loan_id, "user_id": user_id},
            ).fetchone()
            if row is not None:
                record_event(conn, user_id, "loan_added" if row.pop("inserted") else "loan_saved")
            return row
    except errors.InsufficientPrivilege as e:
        # Row-level security refuses to update another user's row with an error
        # rather than zero rows. A missing table grant uses the same SQLSTATE
        # and must stay a server error.
        if "row-level security" in (e.diag.message_primary or ""):
            return None
        raise


def delete_loan(user_id: str, loan_id: UUID) -> bool:
    with db.transaction(user_id) as conn:
        deleted = conn.execute(
            "DELETE FROM loans WHERE loan_id = %s AND user_id = %s", (loan_id, user_id)
        ).rowcount
        if deleted:
            record_event(conn, user_id, "loan_removed")
        return bool(deleted)
