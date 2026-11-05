"""
BloodConnect History Service Database Layer
Owns donation_records and receiving_records tables.
Enforces separation of clinical and audit history from physical inventory mutation.
"""

from typing import Optional
from shared.common.database import get_service_db

SERVICE_NAME = "history"


def init_history_db(db_path_or_dir: Optional[str] = None) -> None:
    """Initializes isolated tables for donation and receiving records."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS donation_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id TEXT UNIQUE NOT NULL,
                donor_id TEXT NOT NULL,
                blood_bank_name TEXT NOT NULL,
                blood_group TEXT NOT NULL,
                component TEXT DEFAULT 'Whole Blood',
                units INTEGER DEFAULT 1,
                donation_date TEXT NOT NULL,
                verification_status TEXT DEFAULT 'Verified',
                verified_by_staff_id TEXT NOT NULL,
                verified_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS receiving_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id TEXT UNIQUE NOT NULL,
                recipient_id TEXT NOT NULL,
                emergency_request_id TEXT,
                hospital_name TEXT NOT NULL,
                blood_group TEXT NOT NULL,
                component TEXT DEFAULT 'Whole Blood',
                units INTEGER NOT NULL,
                receiving_date TEXT NOT NULL,
                verification_status TEXT DEFAULT 'Verified',
                verified_by_staff_id TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.close()
