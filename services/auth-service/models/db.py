"""
BloodConnect Auth Service Database Layer
Owns authentication tables: auth_users, refresh_tokens, and otp_codes.
"""

import os
import hashlib
import secrets
import time
from typing import Optional, Dict, Any
from shared.common.database import get_service_db, DatabaseConnection
from shared.security.passwords import hash_password

SERVICE_NAME = "auth"


def init_auth_db(db_path_or_dir: Optional[str] = None) -> None:
    """Initializes Auth Service tables idempotently."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS auth_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                email_verified INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS refresh_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_hash TEXT UNIQUE NOT NULL,
                user_id TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                revoked INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS otp_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                purpose TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                is_used INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.close()


def seed_default_admin(db_path_or_dir: Optional[str] = None) -> None:
    """Seeds default initial administrative user and demo accounts if not present."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        admin_email = os.environ.get("ADMIN_DEFAULT_EMAIL", "admin@bloodconnect.local").strip().lower()
        row = conn.execute("SELECT id FROM auth_users WHERE LOWER(email) = LOWER(?)", (admin_email,)).fetchone()
        if not row:
            admin_pwd = os.environ.get("ADMIN_DEFAULT_PASSWORD", "AdminPass@2026")
            admin_hash = hash_password(admin_pwd)
            conn.execute(
                """
                INSERT INTO auth_users (user_id, email, password_hash, role, is_active, email_verified)
                VALUES (?, ?, ?, 'admin', 1, 1)
                """,
                ("ADM-SYSTEM-01", admin_email, admin_hash),
            )

        # Seed staff demo user
        staff_email = "staff.apollo@hospital.local"
        staff_row = conn.execute("SELECT id FROM auth_users WHERE LOWER(email) = LOWER(?)", (staff_email,)).fetchone()
        if not staff_row:
            conn.execute(
                """
                INSERT INTO auth_users (user_id, email, password_hash, role, is_active, email_verified)
                VALUES (?, ?, ?, 'hospital_staff', 1, 1)
                """,
                ("STF-APOLLO-01", staff_email, hash_password("StaffPass@2026")),
            )
    conn.close()
