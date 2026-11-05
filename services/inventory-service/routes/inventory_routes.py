"""
BloodConnect Inventory Service API Routes
Manages blood stock transactions (DONATION_IN, ISSUE_OUT, TRANSFER, ADJUSTMENT, DISCARD),
enforces negative inventory prevention, transaction logging, idempotency, and alerts.
"""

import json
import secrets
from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify
from shared.common.database import get_service_db
from shared.common.response import json_success, json_error
from shared.configuration.config import get_service_url
from shared.common.client import ServiceClient
from models.db import (
    SERVICE_NAME,
    VALID_COMPONENTS,
    VALID_TRANSACTIONS,
)

inventory_bp = Blueprint("inventory", __name__)


def _emit_audit_log(actor_id: str, actor_role: str, action: str, entity_type: str, entity_id: str, details: dict):
    try:
        audit_client = ServiceClient(get_service_url("audit"), default_timeout=2.0)
        audit_client.post("/api/audit/logs", json_data={
            "actor_id": actor_id,
            "actor_role": actor_role,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "details": details,
            "ip_address": request.remote_addr or "127.0.0.1",
        })
    except Exception:
        pass


def _trigger_notification(notification_type: str, recipient: str, subject: str, body: str):
    try:
        notif_client = ServiceClient(get_service_url("notification"), default_timeout=2.0)
        notif_client.post("/api/notifications/dispatch", json_data={
            "recipient": recipient,
            "notification_type": notification_type,
            "subject": subject,
            "body": body,
        })
    except Exception:
        pass


@inventory_bp.route("/stock", methods=["GET"])
def get_inventory():
    """Queries blood stock availability with blood group, city, and component filtering."""
    blood_group = request.args.get("blood_group", "").strip().upper()
    city = request.args.get("city", "").strip()
    component = request.args.get("component", "").strip()

    conn = get_service_db(SERVICE_NAME)
    try:
        query = "SELECT * FROM inventory_stock WHERE status = 'AVAILABLE' AND units_available > 0"
        params = []
        if blood_group:
            query += " AND blood_group = ?"
            params.append(blood_group)
        if city:
            query += " AND LOWER(city) LIKE LOWER(?)"
            params.append(f"%{city}%")
        if component:
            query += " AND component = ?"
            params.append(component)

        query += " ORDER BY expiry_date ASC"
        rows = conn.execute(query, params).fetchall()
        return json_success([dict(r) for r in rows])
    finally:
        conn.close()


@inventory_bp.route("/stock/<stock_id>", methods=["GET"])
def get_stock_item(stock_id: str):
    """Retrieves specific stock item details."""
    conn = get_service_db(SERVICE_NAME)
    try:
        row = conn.execute("SELECT * FROM inventory_stock WHERE stock_id = ?", (stock_id,)).fetchone()
        if not row:
            return json_error("Stock batch not found.", status_code=404)
        return json_success(dict(row))
    finally:
        conn.close()


@inventory_bp.route("/donation", methods=["POST"])
def add_donation_to_inventory():
    """
    Adds collected blood donations to inventory (DONATION_IN).
    Ensures transactional consistency, logs transaction, and updates History Service.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    blood_bank_id = data.get("blood_bank_id", "").strip()
    blood_bank_name = data.get("blood_bank_name", "District Blood Center").strip()
    city = data.get("city", "Mumbai").strip()
    blood_group = data.get("blood_group", "").strip().upper()
    component = data.get("component", "Whole Blood").strip()
    donor_id = data.get("donor_id", "").strip()
    staff_id = data.get("staff_id", "STF-DEFAULT-01").strip()

    try:
        units = int(data.get("units", 1))
        if units <= 0:
            return json_error("Units must be a positive integer.", status_code=400)
    except (ValueError, TypeError):
        return json_error("Invalid units value.", status_code=400)

    if not blood_group or not staff_id:
        return json_error("Blood group and staff ID are mandatory.", status_code=400)

    now = datetime.now()
    collection_date = data.get("collection_date", now.strftime("%Y-%m-%d"))
    expiry_days = 35 if component == "Whole Blood" else (5 if component == "Platelets" else 42)
    expiry_date = (now + timedelta(days=expiry_days)).strftime("%Y-%m-%d")

    stock_id = f"STK-{secrets.token_hex(4).upper()}"
    txn_id = f"TXN-{secrets.token_hex(6).upper()}"

    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO inventory_stock (
                    stock_id, blood_bank_id, blood_bank_name, city, blood_group,
                    component, units_available, collection_date, expiry_date, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'AVAILABLE')
                """,
                (stock_id, blood_bank_id or "BB-MAIN", blood_bank_name, city, blood_group, component, units, collection_date, expiry_date),
            )

            conn.execute(
                """
                INSERT INTO inventory_transactions (
                    transaction_id, stock_id, blood_bank_id, transaction_type,
                    units, reference_id, staff_id, notes
                ) VALUES (?, ?, ?, 'DONATION_IN', ?, ?, ?, ?)
                """,
                (txn_id, stock_id, blood_bank_id or "BB-MAIN", units, donor_id or None, staff_id, f"Donation from donor {donor_id}"),
            )

        # Notify History Service to record official clinical donation record
        if donor_id:
            try:
                hist_client = ServiceClient(get_service_url("history"), default_timeout=2.0)
                hist_client.post("/api/history/donation", json_data={
                    "donor_id": donor_id,
                    "blood_bank_name": blood_bank_name,
                    "blood_group": blood_group,
                    "component": component,
                    "units": units,
                    "donation_date": collection_date,
                    "staff_id": staff_id,
                })
            except Exception:
                pass

        _emit_audit_log(
            actor_id=staff_id,
            actor_role="staff",
            action="INVENTORY_DONATION_IN",
            entity_type="INVENTORY_STOCK",
            entity_id=stock_id,
            details={"units": units, "blood_group": blood_group, "donor_id": donor_id},
        )

        return json_success({
            "stock_id": stock_id,
            "transaction_id": txn_id,
            "units_added": units,
            "expiry_date": expiry_date,
        }, message="Blood donation successfully recorded and added to inventory.", status_code=201)
    finally:
        conn.close()


@inventory_bp.route("/issue", methods=["POST"])
def issue_blood():
    """
    Issues blood units from inventory (ISSUE_OUT).
    Guarantees:
    - Negative inventory prevention
    - Idempotency with X-Idempotency-Key
    - Complete transaction logging
    - Low-stock alert triggers
    """
    idempotency_key = request.headers.get("X-Idempotency-Key", "").strip()
    data = request.get_json(silent=True) or request.form.to_dict()

    stock_id = data.get("stock_id", "").strip()
    staff_id = data.get("staff_id", "STF-DEFAULT-01").strip()
    recipient_id = data.get("recipient_id", "").strip()
    hospital_name = data.get("hospital_name", "City Hospital").strip()
    notes = data.get("notes", "").strip()

    try:
        units_to_issue = int(data.get("units", 1))
        if units_to_issue <= 0:
            return json_error("Units must be greater than zero.", status_code=400)
    except (ValueError, TypeError):
        return json_error("Invalid units value.", status_code=400)

    if not stock_id or not staff_id:
        return json_error("Stock ID and Staff ID are mandatory.", status_code=400)

    conn = get_service_db(SERVICE_NAME)
    try:
        # Check idempotency
        if idempotency_key:
            cached = conn.execute(
                "SELECT response_json FROM idempotency_keys WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if cached:
                cached_data = json.loads(cached["response_json"])
                return json_success(cached_data, message="Request fulfilled (Idempotent response).")

        with conn:
            stock = conn.execute("SELECT * FROM inventory_stock WHERE stock_id = ?", (stock_id,)).fetchone()
            if not stock:
                return json_error("Inventory batch not found.", status_code=404)

            available = stock["units_available"]
            if available < units_to_issue:
                return json_error(
                    f"Insufficient stock: requested {units_to_issue} units, but only {available} units available.",
                    status_code=400,
                )

            new_available = available - units_to_issue
            new_status = "AVAILABLE" if new_available > 0 else "DEPLETED"

            conn.execute(
                """
                UPDATE inventory_stock
                SET units_available = ?, status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE stock_id = ?
                """,
                (new_available, new_status, stock_id),
            )

            txn_id = f"TXN-{secrets.token_hex(6).upper()}"
            conn.execute(
                """
                INSERT INTO inventory_transactions (
                    transaction_id, stock_id, blood_bank_id, transaction_type,
                    units, reference_id, staff_id, notes
                ) VALUES (?, ?, ?, 'ISSUE_OUT', ?, ?, ?, ?)
                """,
                (txn_id, stock_id, stock["blood_bank_id"], units_to_issue, recipient_id or None, staff_id, notes),
            )

            response_payload = {
                "transaction_id": txn_id,
                "stock_id": stock_id,
                "units_issued": units_to_issue,
                "remaining_units": new_available,
                "blood_group": stock["blood_group"],
                "hospital_name": hospital_name,
            }

            if idempotency_key:
                conn.execute(
                    """
                    INSERT INTO idempotency_keys (idempotency_key, request_hash, response_json)
                    VALUES (?, ?, ?)
                    """,
                    (idempotency_key, stock_id, json.dumps(response_payload)),
                )

        # Notify History Service for recipient history
        if recipient_id:
            try:
                hist_client = ServiceClient(get_service_url("history"), default_timeout=2.0)
                hist_client.post("/api/history/receiving", json_data={
                    "recipient_id": recipient_id,
                    "hospital_name": hospital_name,
                    "blood_group": stock["blood_group"],
                    "component": stock["component"],
                    "units": units_to_issue,
                    "receiving_date": datetime.now().strftime("%Y-%m-%d"),
                    "staff_id": staff_id,
                })
            except Exception:
                pass

        # Check for low-stock condition
        if new_available <= 3:
            _trigger_notification(
                notification_type="LOW_STOCK",
                recipient="bloodbank.operations@bloodconnect.local",
                subject=f"CRITICAL LOW STOCK ALERT: {stock['blood_group']} at {stock['blood_bank_name']}",
                body=f"Remaining available units for {stock['blood_group']} ({stock['component']}) dropped to {new_available} units.",
            )

        _emit_audit_log(
            actor_id=staff_id,
            actor_role="staff",
            action="INVENTORY_ISSUE_OUT",
            entity_type="INVENTORY_STOCK",
            entity_id=stock_id,
            details=response_payload,
        )

        return json_success(response_payload, message="Blood units successfully issued.")
    finally:
        conn.close()


@inventory_bp.route("/transactions", methods=["GET"])
def get_transactions():
    """Retrieves full audit log of blood stock movements."""
    stock_id = request.args.get("stock_id", "").strip()
    blood_bank_id = request.args.get("blood_bank_id", "").strip()
    txn_type = request.args.get("type", "").strip().upper()

    conn = get_service_db(SERVICE_NAME)
    try:
        query = "SELECT * FROM inventory_transactions WHERE 1=1"
        params = []
        if stock_id:
            query += " AND stock_id = ?"
            params.append(stock_id)
        if blood_bank_id:
            query += " AND blood_bank_id = ?"
            params.append(blood_bank_id)
        if txn_type:
            query += " AND transaction_type = ?"
            params.append(txn_type)

        query += " ORDER BY id DESC LIMIT 100"
        rows = conn.execute(query, params).fetchall()
        return json_success([dict(r) for r in rows])
    finally:
        conn.close()


@inventory_bp.route("/alerts/near-expiry", methods=["GET"])
def near_expiry_alerts():
    """Returns blood batches expiring within the specified days (default 7 days)."""
    days = int(request.args.get("days", 7))
    threshold_date = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")

    conn = get_service_db(SERVICE_NAME)
    try:
        rows = conn.execute(
            """
            SELECT * FROM inventory_stock
            WHERE status = 'AVAILABLE' AND units_available > 0 AND expiry_date <= ?
            ORDER BY expiry_date ASC
            """,
            (threshold_date,),
        ).fetchall()
        return json_success([dict(r) for r in rows])
    finally:
        conn.close()


@inventory_bp.route("/health", methods=["GET"])
def health():
    """Service health check."""
    db_ok = False
    try:
        conn = get_service_db(SERVICE_NAME)
        conn.execute("SELECT 1").fetchone()
        conn.close()
        db_ok = True
    except Exception:
        db_ok = False

    return jsonify({
        "status": "healthy" if db_ok else "degraded",
        "service": "inventory-service",
        "database": "connected" if db_ok else "error",
    }), 200 if db_ok else 503
