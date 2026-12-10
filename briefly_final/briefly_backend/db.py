"""psycopg v3 ConnectionPool configured for Neon PgBouncer transaction mode & cold-start retries."""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Iterator

from briefly_backend.errors import BackendError


def create_pool(dsn: str, *, min_size: int = 1, max_size: int = 5) -> Any:
    from psycopg_pool import ConnectionPool

    def _configure(conn: Any) -> None:
        conn.prepare_threshold = None  # Mandatory for PgBouncer transaction pooling

    return ConnectionPool(
        conninfo=dsn,
        min_size=min_size,
        max_size=max_size,
        configure=_configure,
        kwargs={"connect_timeout": 15},
    )


@contextmanager
def transaction(pool: Any, retries: int = 2) -> Iterator[Any]:
    """Acquire a pooled connection with Neon cold-start retry and automatic commit/rollback."""
    ctx = None
    conn = None
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            ctx = pool.connection()
            conn = ctx.__enter__()
            break
        except Exception as exc:
            last_exc = exc
            if attempt >= retries:
                raise BackendError("Database is temporarily unavailable. Please try again in a moment.") from last_exc
            time.sleep(0.8 * (attempt + 1))

    assert ctx is not None and conn is not None
    try:
        yield conn
        conn.commit()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        ctx.__exit__(type(exc), exc, exc.__traceback__)
        raise
    else:
        ctx.__exit__(None, None, None)
