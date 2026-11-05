"""
BloodConnect History Service API Routes
Provides user-facing clinical donation and receiving history.
Strictly displays verified records and does not directly mutate physical inventory.
"""

import secrets
from flask import Blueprint, request, jsonify
from shared.common.database import get_service_db
from shared.common.response import json_success, json_error
from shared.configuration.config import get_service_url
from shared.common.client import ServiceClient
from models.db import SERVICE_NAME

history_bp = Blueprint("history", __name__)


@history_bp.route("/donation", methods=["POST"])
def record_donation():
    """
    Creates an immutable clinical donation record for a donor.
    Called by Inventory Service upon verified collection or authorized hospital staff.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    donor_id = data.get("donor_id", "").strip()
    blood_bank_name = data.get("blood_bank_name", "Blood Bank").strip()
    blood_group = data.get("blood_group", "").strip().upper()
    component = data.get("component", "Whole Blood").strip()
    donation_date = data.get("donation_date", "").strip()
    staff_id = data.get("staff_id", "STF-DEFAULT-01").strip()
    units = int(data.get("units", 1))

    if not donor_id or not blood_bank_name or not donation_date:
        return json_error("Donor ID, blood bank name, and donation date are mandatory.", status_code=400)

    record_id = f"DONREC-{secrets.token_hex(5).upper()}"
    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO donation_records (
                    record_id, donor_id, blood_bank_name, blood_group,
                    component, units, donation_date, verification_status,
                    verified_by_staff_id, verified_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Verified', ?, CURRENT_TIMESTAMP)
                """,
                (record_id, donor_id, blood_bank_name, blood_group, component, units, donation_date, staff_id),
            )
        return json_success({
            "record_id": record_id,
            "donor_id": donor_id,
            "verification_status": "Verified",
        }, message="Donation record permanently saved.", status_code=201)
    finally:
        conn.close()


@history_bp.route("/donor/<donor_id>", methods=["GET"])
def get_donor_history(donor_id: str):
    """
    Retrieves the complete verified donation track record for a donor.
    Strictly filters to verified records for official medical verification.
    """
    conn = get_service_db(SERVICE_NAME)
    try:
        rows = conn.execute(
            """
            SELECT * FROM donation_records
            WHERE donor_id = ? AND verification_status = 'Verified'
            ORDER BY donation_date DESC, id DESC
            """,
            (donor_id,),
        ).fetchall()
        return json_success([dict(r) for r in rows])
    finally:
        conn.close()


@history_bp.route("/receiving", methods=["POST"])
def record_receiving():
    """
    Records blood receipt record for a recipient/patient.
    Called when units are issued.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    recipient_id = data.get("recipient_id", "").strip()
    hospital_name = data.get("hospital_name", "").strip()
    blood_group = data.get("blood_group", "").strip().upper()
    component = data.get("component", "Whole Blood").strip()
    receiving_date = data.get("receiving_date", "").strip()
    units = int(data.get("units", 1))
    staff_id = data.get("staff_id", "STF-DEFAULT-01").strip()
    emergency_request_id = data.get("emergency_request_id")

    if not recipient_id or not hospital_name or not receiving_date:
        return json_error("Recipient ID, hospital name, and receiving date are mandatory.", status_code=400)

    record_id = f"RECREC-{secrets.token_hex(5).upper()}"
    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO receiving_records (
                    record_id, recipient_id, emergency_request_id, hospital_name,
                    blood_group, component, units, receiving_date,
                    verification_status, verified_by_staff_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Verified', ?)
                """,
                (record_id, recipient_id, emergency_request_id, hospital_name, blood_group, component, units, receiving_date, staff_id),
            )
        return json_success({"record_id": record_id}, message="Recipient record saved.", status_code=201)
    finally:
        conn.close()


@history_bp.route("/recipient/<recipient_id>", methods=["GET"])
def get_recipient_history(recipient_id: str):
    """Retrieves blood receiving history for a patient or recipient."""
    conn = get_service_db(SERVICE_NAME)
    try:
        rows = conn.execute(
            """
            SELECT * FROM receiving_records
            WHERE recipient_id = ? AND verification_status = 'Verified'
            ORDER BY receiving_date DESC, id DESC
            """,
            (recipient_id,),
        ).fetchall()
        return json_success([dict(r) for r in rows])
    finally:
        conn.close()


@history_bp.route("/institution", methods=["GET"])
def get_institution_history():
    """
    Retrieves institutional history (donations received, blood issued, transfers, discards)
    by querying the Inventory Service transactions API.
    Does NOT modify inventory directly.
    """
    blood_bank_id = request.args.get("blood_bank_id", "").strip()
    try:
        inv_client = ServiceClient(get_service_url("inventory"), default_timeout=3.0)
        res = inv_client.get(f"/api/inventory/transactions?blood_bank_id={blood_bank_id}")
        if res.status_code == 200:
            return json_success(res.json().get("data", []))
        return json_error("Failed to query inventory service.", status_code=res.status_code)
    except Exception as e:
        return json_error(f"Error fetching institutional history: {e}", status_code=502)


@history_bp.route("/health", methods=["GET"])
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
        "service": "history-service",
        "database": "connected" if db_ok else "error",
    }), 200 if db_ok else 503
