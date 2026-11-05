"""
BloodConnect Analytics Service Database Layer
Owns analytics_snapshots table for aggregated metrics and trend caching.
"""

from typing import Optional
from shared.common.database import get_service_db

SERVICE_NAME = "analytics"


def init_analytics_db(db_path_or_dir: Optional[str] = None) -> None:
    """Initializes isolated analytics cache tables."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analytics_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_date TEXT NOT NULL,
                blood_group TEXT NOT NULL,
                component TEXT NOT NULL,
                city TEXT NOT NULL,
                total_available INTEGER NOT NULL,
                total_demand INTEGER NOT NULL,
                near_expiry_count INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.close()
