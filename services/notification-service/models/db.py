"""
BloodConnect Notification Service Database Layer
Owns notifications ledger for dispatch audits.
"""

from typing import Optional
from shared.common.database import get_service_db

SERVICE_NAME = "notifications"


def init_notification_db(db_path_or_dir: Optional[str] = None) -> None:
    """Initializes isolated notification tables."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                notification_id TEXT UNIQUE NOT NULL,
                recipient TEXT NOT NULL,
                channel TEXT NOT NULL DEFAULT 'EMAIL',
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'SENT',
                notification_type TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.close()
