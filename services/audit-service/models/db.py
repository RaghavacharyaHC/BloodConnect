"""
BloodConnect Audit Service Database Layer
Owns tamper-proof immutable audit_logs table.
"""

from typing import Optional
from shared.common.database import get_service_db

SERVICE_NAME = "audit"


def init_audit_db(db_path_or_dir: Optional[str] = None) -> None:
    """Initializes isolated audit ledger table."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                log_id TEXT UNIQUE NOT NULL,
                actor_id TEXT NOT NULL,
                actor_role TEXT NOT NULL DEFAULT 'user',
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                ip_address TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.close()
