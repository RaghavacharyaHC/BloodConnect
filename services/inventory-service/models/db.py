"""
BloodConnect Inventory Service Database Layer
Owns inventory_stock, inventory_transactions, and idempotency_keys tables.
Enforces strict stock bounds, negative-inventory prevention, and transaction logging.
"""

import os
import secrets
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from shared.common.database import get_service_db, DatabaseConnection

SERVICE_NAME = "inventory"
VALID_COMPONENTS = {"Whole Blood", "Red Blood Cells", "Platelets", "Plasma"}
VALID_TRANSACTIONS = {"DONATION_IN", "ISSUE_OUT", "TRANSFER_IN", "TRANSFER_OUT", "ADJUSTMENT", "DISCARD"}


def init_inventory_db(db_path_or_dir: Optional[str] = None) -> None:
    """Initializes isolated tables for inventory ownership."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory_stock (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stock_id TEXT UNIQUE NOT NULL,
                blood_bank_id TEXT NOT NULL,
                blood_bank_name TEXT NOT NULL,
                city TEXT NOT NULL,
                blood_group TEXT NOT NULL,
                component TEXT NOT NULL DEFAULT 'Whole Blood',
                units_available INTEGER NOT NULL CHECK (units_available >= 0),
                collection_date TEXT NOT NULL,
                expiry_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'AVAILABLE',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id TEXT UNIQUE NOT NULL,
                stock_id TEXT NOT NULL,
                blood_bank_id TEXT NOT NULL,
                transaction_type TEXT NOT NULL,
                units INTEGER NOT NULL,
                reference_id TEXT,
                staff_id TEXT NOT NULL,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS idempotency_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                idempotency_key TEXT UNIQUE NOT NULL,
                request_hash TEXT NOT NULL,
                response_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    conn.close()


def seed_sample_inventory(db_path_or_dir: Optional[str] = None) -> None:
    """Seeds verified initial inventory for demonstration."""
    conn = get_service_db(SERVICE_NAME, db_path_or_dir)
    with conn:
        count = conn.execute("SELECT COUNT(*) as cnt FROM inventory_stock").fetchone()["cnt"]
        if count == 0:
            today = datetime.now()
            sample_batches = [
                ("BB-MUMBAI-01", "City Life Blood Bank & Hospital", "Mumbai", "O+", "Whole Blood", 14, 5, 30),
                ("BB-DELHI-01", "Red Cross District Center", "Delhi", "A+", "Whole Blood", 8, 3, 32),
                ("BB-BLR-01", "Apollo Care Blood Center", "Bengaluru", "B+", "Red Blood Cells", 16, 7, 28),
                ("BB-PUNE-01", "Campus Health Center Blood Reserve", "Pune", "AB+", "Whole Blood", 6, 2, 33),
                ("BB-HYD-01", "Grace Memorial Hospital", "Hyderabad", "O-", "Whole Blood", 3, 10, 25),
                ("BB-MAA-01", "Metropolitan Blood Trust", "Chennai", "A-", "Platelets", 5, 2, 5),
            ]
            for bank_id, bank_name, city, bg, comp, units, days_ago, days_valid in sample_batches:
                stock_id = f"STK-{secrets.token_hex(4).upper()}"
                coll_date = (today - timedelta(days=days_ago)).strftime("%Y-%m-%d")
                exp_date = (today + timedelta(days=days_valid)).strftime("%Y-%m-%d")
                conn.execute(
                    """
                    INSERT INTO inventory_stock (
                        stock_id, blood_bank_id, blood_bank_name, city, blood_group,
                        component, units_available, collection_date, expiry_date, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'AVAILABLE')
                    """,
                    (stock_id, bank_id, bank_name, city, bg, comp, units, coll_date, exp_date),
                )
                conn.execute(
                    """
                    INSERT INTO inventory_transactions (
                        transaction_id, stock_id, blood_bank_id, transaction_type,
                        units, reference_id, staff_id, notes
                    ) VALUES (?, ?, ?, 'DONATION_IN', ?, 'INITIAL-SEED', 'STF-SYSTEM-01', 'Initial stock seed')
                    """,
                    (f"TXN-{secrets.token_hex(6).upper()}", stock_id, bank_id, units),
                )
    conn.close()
