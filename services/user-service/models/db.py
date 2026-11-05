"""
BloodConnect User & Verification Service Database Layer
Owns user_profiles, user_consent, and verification_requests tables.
"""

import secrets
from typing import Optional, Dict, Any, List
from shared.common.database import get_service_db, DatabaseConnection

SERVICE_NAME = "users"
VALID_BLOOD_GROUPS = {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}


def init_user_db(db_path_or_dir: Optional[str] = None) -> None:
    """Initializes User and Verification service database tables."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                blood_group TEXT,
                age INTEGER,
                gender TEXT DEFAULT 'Unspecified',
                phone TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                city TEXT NOT NULL,
                qr_token TEXT UNIQUE NOT NULL,
                is_available INTEGER DEFAULT 1,
                institution_name TEXT,
                employee_id TEXT,
                contact_preferences TEXT DEFAULT 'ANY',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_consent (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                purpose TEXT NOT NULL,
                is_consented INTEGER DEFAULT 1,
                consented_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                withdrawn_at TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS verification_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT UNIQUE NOT NULL,
                institution_type TEXT NOT NULL,
                institution_name TEXT NOT NULL,
                id_number TEXT NOT NULL,
                document_path TEXT,
                linkedin_url TEXT,
                status TEXT DEFAULT 'Pending Review',
                reviewer_id TEXT,
                review_notes TEXT,
                reviewed_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.close()


def generate_unique_donor_id(conn: DatabaseConnection) -> str:
    """Generates unique professional donor ID formatted as BC-2026-XXXX."""
    for _ in range(25):
        suffix = secrets.token_hex(2).upper()
        candidate = f"BC-2026-{suffix}"
        row = conn.execute("SELECT 1 FROM user_profiles WHERE user_id = ?", (candidate,)).fetchone()
        if not row:
            return candidate
    return f"BC-2026-{secrets.token_hex(4).upper()}"


def generate_qr_token() -> str:
    """Generates a cryptographically strong 256-bit URL-safe token for QR profile links."""
    return secrets.token_urlsafe(32)


def mask_phone(phone: Optional[str]) -> str:
    """Masks phone number for privacy: '+91 9876543210' -> '+91 98*****210'."""
    if not phone:
        return "Protected"
    cleaned = phone.strip()
    if len(cleaned) <= 5:
        return "***"
    return f"{cleaned[:4]}*****{cleaned[-3:]}"
