"""Shared Postgres access for the API and the scheduled jobs.

Every query runs inside `transaction()`. It sets the signed-in user for
row-level security with transaction scope, so the value disappears at commit or
rollback and cannot leak to the next request that borrows the connection (or
the next client behind Neon's transaction-mode pooler).
"""

import os
import threading
from contextlib import contextmanager
from typing import Iterator, Optional

from dotenv import load_dotenv
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.numeric import FloatLoader
from psycopg_pool import ConnectionPool

load_dotenv()

# Read by the row-level security policies in migrations/neon/005_roles_and_security.sql.
USER_SETTING = "app.user_id"
CONNECT_TIMEOUT_SECONDS = 10
POOL_WAIT_SECONDS = 10
STATEMENT_TIMEOUT_MS = 5000

_pool: Optional[ConnectionPool] = None
_pool_lock = threading.Lock()


class DatabaseNotConfiguredError(RuntimeError):
    """DATABASE_URL is missing."""


def _configure(conn: Connection) -> None:
    # Numeric columns become JSON numbers; the frontend calls toFixed() on them.
    conn.adapters.register_loader("numeric", FloatLoader)


def get_pool() -> ConnectionPool:
    global _pool
    with _pool_lock:
        if _pool is None:
            url = os.getenv("DATABASE_URL")
            if not url:
                raise DatabaseNotConfiguredError("DATABASE_URL is not set")
            _pool = ConnectionPool(
                url,
                min_size=0,
                max_size=int(os.getenv("DATABASE_POOL_SIZE", "10")),
                timeout=POOL_WAIT_SECONDS,
                max_idle=120,
                # Neon may close idle connections when the compute sleeps.
                check=ConnectionPool.check_connection,
                configure=_configure,
                kwargs={
                    "row_factory": dict_row,
                    "connect_timeout": CONNECT_TIMEOUT_SECONDS,
                    # Prepared statements do not survive a transaction-mode pooler.
                    "prepare_threshold": None,
                },
                open=True,
            )
        return _pool


def close_pool() -> None:
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


@contextmanager
def transaction(user_id: Optional[str] = None) -> Iterator[Connection]:
    """One transaction: commits on success, rolls back on any exception.

    Pass `user_id` for anything that touches a user's rows. Without it the
    setting is empty and row-level security hides all user data.
    """
    with get_pool().connection() as conn:
        conn.execute(
            "SELECT set_config(%s, %s, true), set_config('statement_timeout', %s, true)",
            (USER_SETTING, user_id or "", str(STATEMENT_TIMEOUT_MS)),
        )
        yield conn

