"""Apply workspace and account migrations from an operator-managed database connection."""

import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql

MIGRATIONS = Path(__file__).resolve().parents[1] / "data" / "migrations"


def run() -> int:
    dsn = os.getenv("RESOLVEAI_MIGRATION_DSN")
    password = os.getenv("AUTH_DB_PASSWORD")
    if not dsn or not password:
        print("Set RESOLVEAI_MIGRATION_DSN and AUTH_DB_PASSWORD before migrating.", file=sys.stderr)
        return 1
    try:
        with psycopg.connect(dsn, autocommit=True, connect_timeout=10) as conn:
            conn.execute((MIGRATIONS / "workspace.sql").read_text(encoding="utf-8"))
            with conn.transaction():
                conn.execute("""
                    DO $$
                    BEGIN
                        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'resolveai_auth') THEN
                            CREATE ROLE resolveai_auth LOGIN;
                        END IF;
                    END
                    $$;
                """)
                conn.execute(sql.SQL("ALTER ROLE resolveai_auth PASSWORD {}").format(sql.Literal(password)))
                conn.execute((MIGRATIONS / "account_tables.sql").read_text(encoding="utf-8"))
    except psycopg.Error as exc:
        print(f"ResolveAI migration failed ({type(exc).__name__}, SQLSTATE {exc.sqlstate}).", file=sys.stderr)
        return 1
    print("ResolveAI workspace and account migrations applied.")
    return 0


if __name__ == "__main__":
    sys.exit(run())
