"""
BloodConnect Emergency Request Service Database Layer
Owns emergency_requests and request_matches tables.
"""

from typing import Optional
from shared.common.database import get_service_db

SERVICE_NAME = "emergency"
VALID_URGENCIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW"}
VALID_STATUSES = {"Pending", "Approved", "Matching", "Partially Fulfilled", "Fulfilled", "Cancelled"}


def init_emergency_db(db_path_or_dir: Optional[str] = None) -> None:
    """Initializes isolated tables for emergency requests."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS emergency_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT UNIQUE NOT NULL,
                requester_id TEXT NOT NULL,
                requester_name TEXT NOT NULL,
                requester_phone TEXT NOT NULL,
                hospital_id TEXT,
                hospital_name TEXT NOT NULL,
                blood_group TEXT NOT NULL,
                component TEXT NOT NULL DEFAULT 'Whole Blood',
                units_required INTEGER NOT NULL CHECK (units_required > 0),
                units_fulfilled INTEGER DEFAULT 0,
                city TEXT NOT NULL,
                urgency TEXT NOT NULL DEFAULT 'HIGH',
                status TEXT NOT NULL DEFAULT 'Pending',
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS request_matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id TEXT UNIQUE NOT NULL,
                request_id TEXT NOT NULL,
                matched_entity_type TEXT NOT NULL,
                matched_entity_id TEXT NOT NULL,
                status TEXT DEFAULT 'SUGGESTED',
                matched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.close()
