"""
BloodConnect Shared Database Layer
Provides strict database-per-service isolation.
Supports PostgreSQL (with dedicated per-service schemas) and SQLite fallback (with dedicated per-service .db files).
"""

import os
import sqlite3
from typing import Optional, Dict, Any, List

try:
    import psycopg2
    import psycopg2.extras
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DATA_DIR = os.path.join(BASE_DIR, "database", "data")


def normalize_postgres_url(url: str) -> str:
    """Normalizes postgres:// scheme to postgresql:// and enforces SSL mode if unspecified."""
    url = url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if "sslmode=" not in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}sslmode=require"
    return url


class PostgresCursorWrapper:
    """Cursor wrapper for psycopg2 cursor with uniform dict row mapping."""
    def __init__(self, cursor):
        self.cursor = cursor

    def fetchone(self) -> Optional[Dict[str, Any]]:
        row = self.cursor.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> List[Dict[str, Any]]:
        rows = self.cursor.fetchall()
        return [dict(r) for r in rows]

    @property
    def lastrowid(self):
        return getattr(self.cursor, "lastrowid", None)

    def __iter__(self):
        for row in self.cursor:
            yield dict(row)

    def close(self):
        self.cursor.close()


class DatabaseConnection:
    """Unified connection wrapper for PostgreSQL and SQLite."""
    def __init__(self, raw_conn, engine_type: str = "sqlite"):
        self.raw_conn = raw_conn
        self.engine_type = engine_type

    def execute(self, sql: str, params=None):
        params = params or ()
        if self.engine_type == "postgres":
            pg_sql = sql.replace("?", "%s")
            cursor = self.raw_conn.cursor()
            cursor.execute(pg_sql, params)
            return PostgresCursorWrapper(cursor)
        else:
            return self.raw_conn.execute(sql, params)

    def commit(self):
        self.raw_conn.commit()

    def rollback(self):
        self.raw_conn.rollback()

    def close(self):
        self.raw_conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            self.rollback()
        else:
            self.commit()


def get_service_db(service_name: str, db_path_or_dir: Optional[str] = None) -> DatabaseConnection:
    """
    Returns an isolated database connection for the specific microservice.
    - PostgreSQL: Schema isolation (e.g. 'auth', 'users', 'inventory')
    - SQLite: Dedicated database file (e.g. 'auth.db', 'inventory.db')
    """
    clean_name = service_name.lower().replace("-service", "").replace("-", "_")
    url = (os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or "").strip()

    # If db_path_or_dir is provided or no postgres URL is configured, use isolated SQLite
    if db_path_or_dir or not (url.startswith("postgres://") or url.startswith("postgresql://")):
        if db_path_or_dir and os.path.isfile(db_path_or_dir):
            file_path = db_path_or_dir
        elif db_path_or_dir and os.path.isdir(db_path_or_dir):
            file_path = os.path.join(db_path_or_dir, f"{clean_name}.db")
        else:
            data_dir = os.environ.get("BLOODCONNECT_DATA_DIR", DEFAULT_DATA_DIR)
            os.makedirs(data_dir, exist_ok=True)
            file_path = os.path.join(data_dir, f"{clean_name}.db")

        raw_conn = sqlite3.connect(file_path)
        raw_conn.row_factory = sqlite3.Row
        raw_conn.execute("PRAGMA foreign_keys = ON;")
        return DatabaseConnection(raw_conn, engine_type="sqlite")

    # PostgreSQL schema-per-service isolation
    if not PSYCOPG2_AVAILABLE:
        raise RuntimeError("PostgreSQL DATABASE_URL provided, but psycopg2-binary is not installed.")

    dsn = normalize_postgres_url(url)
    raw_conn = psycopg2.connect(dsn, cursor_factory=psycopg2.extras.RealDictCursor)

    # Enforce schema isolation for this service
    with raw_conn.cursor() as cur:
        cur.execute(f"CREATE SCHEMA IF NOT EXISTS {clean_name};")
        cur.execute(f"SET search_path TO {clean_name}, public;")
    raw_conn.commit()

    return DatabaseConnection(raw_conn, engine_type="postgres")
