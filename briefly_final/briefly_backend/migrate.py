"""Idempotent, advisory-locked SQL migration runner using the derived direct Neon URL."""
from __future__ import annotations

from pathlib import Path

from briefly_backend.config import BackendConfig

_MIGRATION_LOCK_ID = 84729104


def run_migrations(direct_dsn: str | None = None, migrations_dir: Path | None = None) -> list[str]:
    import psycopg

    dsn = direct_dsn or BackendConfig.load(require_direct=True, require_gemini=False).database_url_direct
    mdir = migrations_dir or (Path(__file__).resolve().parent / "migrations")
    applied: list[str] = []

    with psycopg.connect(dsn, connect_timeout=20) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_ID,))
            try:
                cur.execute(
                    "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
                )
                conn.commit()

                cur.execute("SELECT version FROM schema_migrations")
                existing = {row[0] for row in cur.fetchall()}

                for sql_file in sorted(mdir.glob("*.sql")):
                    ver = sql_file.name
                    if ver in existing:
                        continue
                    cur.execute(sql_file.read_text(encoding="utf-8"))
                    cur.execute(
                        "INSERT INTO schema_migrations (version) VALUES (%s) ON CONFLICT DO NOTHING",
                        (ver,),
                    )
                    conn.commit()
                    applied.append(ver)
            finally:
                cur.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_LOCK_ID,))
                conn.commit()
    return applied


if __name__ == "__main__":
    done = run_migrations()
    print(f"Applied migrations: {done or 'none (already up to date)'}")
