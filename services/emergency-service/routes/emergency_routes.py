"""
BloodConnect Emergency Request Service API Routes
Coordinates life-saving emergency requests, matches blood bank reserves and consented donors,
and triggers emergency broadcast alerts while enforcing medical verification safeguards.
"""

import secrets
from flask import Blueprint, request, jsonify
from shared.common.database import get_service_db
from shared.common.response import json_success, json_error
from shared.configuration.config import get_service_url
from shared.common.client import ServiceClient
from models.db import (
    SERVICE_NAME,
    VALID_URGENCIES,
    VALID_STATUSES,
)

emergency_bp = Blueprint("emergency", __name__)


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


def _trigger_broadcast(recipient: str, request_id: str, blood_group: str, hospital_name: str, city: str, urgency: str):
    try:
        notif_client = ServiceClient(get_service_url("notification"), default_timeout=2.0)
        notif_client.post("/api/notifications/dispatch", json_data={
            "recipient": recipient,
            "notification_type": "EMERGENCY_BROADCAST",
            "subject": f"URGENT BLOOD ALERT [{urgency}]: {blood_group} Needed at {hospital_name}, {city}",
            "body": f"Emergency request {request_id} opened for {blood_group} blood at {hospital_name}, {city}. If you are an eligible donor, please contact {hospital_name} or log in to BloodConnect.",
        })
    except Exception:
        pass


@emergency_bp.route("/requests", methods=["POST"])
def create_emergency_request():
    """
    Submits a new emergency blood demand.
    Urgency levels: CRITICAL, HIGH, MEDIUM, LOW.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    requester_id = data.get("requester_id", "").strip() or f"REQ-{secrets.token_hex(4).upper()}"
    requester_name = data.get("requester_name", "").strip()
    requester_phone = data.get("requester_phone", "").strip()
    hospital_id = data.get("hospital_id", "").strip()
    hospital_name = data.get("hospital_name", "").strip()
    blood_group = data.get("blood_group", "").strip().upper()
    component = data.get("component", "Whole Blood").strip()
    city = data.get("city", "").strip()
    urgency = data.get("urgency", "HIGH").strip().upper()
    notes = data.get("notes", "").strip()

    try:
        units_required = int(data.get("units_required", 1))
        if units_required <= 0:
            return json_error("Units required must be at least 1.", status_code=400)
    except (ValueError, TypeError):
        return json_error("Invalid units value.", status_code=400)

    if not requester_name or not requester_phone or not hospital_name or not blood_group or not city:
        return json_error("Requester name, phone, hospital name, blood group, and city are mandatory.", status_code=400)

    if urgency not in VALID_URGENCIES:
        urgency = "HIGH"

    request_id = f"EMERG-{secrets.token_hex(4).upper()}"
    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO emergency_requests (
                    request_id, requester_id, requester_name, requester_phone,
                    hospital_id, hospital_name, blood_group, component, units_required,
                    units_fulfilled, city, urgency, status, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 'Matching', ?)
                """,
                (request_id, requester_id, requester_name, requester_phone, hospital_id or None, hospital_name, blood_group, component, units_required, city, urgency, notes),
            )

        # Trigger emergency broadcast notification
        _trigger_broadcast(
            recipient="emergency-alerts@bloodconnect.local",
            request_id=request_id,
            blood_group=blood_group,
            hospital_name=hospital_name,
            city=city,
            urgency=urgency,
        )

        _emit_audit_log(
            actor_id=requester_id,
            actor_role="patient",
            action="EMERGENCY_REQUEST_CREATED",
            entity_type="EMERGENCY_REQUEST",
            entity_id=request_id,
            details={"blood_group": blood_group, "units": units_required, "urgency": urgency, "city": city},
        )

        return json_success({
            "request_id": request_id,
            "status": "Matching",
            "blood_group": blood_group,
            "units_required": units_required,
            "urgency": urgency,
            "hospital_name": hospital_name,
        }, message="Emergency blood request successfully registered and broadcast.", status_code=201)
    finally:
        conn.close()


@emergency_bp.route("/requests", methods=["GET"])
def list_emergency_requests():
    """Lists emergency requests with filters for urgency, status, and city."""
    urgency = request.args.get("urgency", "").strip().upper()
    status = request.args.get("status", "").strip()
    city = request.args.get("city", "").strip()
    blood_group = request.args.get("blood_group", "").strip().upper()

    conn = get_service_db(SERVICE_NAME)
    try:
        query = "SELECT * FROM emergency_requests WHERE 1=1"
        params = []
        if urgency:
            query += " AND urgency = ?"
            params.append(urgency)
        if status:
            query += " AND status = ?"
            params.append(status)
        if city:
            query += " AND LOWER(city) LIKE LOWER(?)"
            params.append(f"%{city}%")
        if blood_group:
            query += " AND blood_group = ?"
            params.append(blood_group)

        # Sort CRITICAL first, then HIGH, then created date
        query += """
            ORDER BY
                CASE urgency
                    WHEN 'CRITICAL' THEN 1
                    WHEN 'HIGH' THEN 2
                    WHEN 'MEDIUM' THEN 3
                    ELSE 4
                END, created_at DESC
        """
        rows = conn.execute(query, params).fetchall()
        return json_success([dict(r) for r in rows])
    finally:
        conn.close()


@emergency_bp.route("/requests/<request_id>", methods=["GET"])
def get_request_details(request_id: str):
    """Retrieves single emergency request record."""
    conn = get_service_db(SERVICE_NAME)
    try:
        row = conn.execute("SELECT * FROM emergency_requests WHERE request_id = ?", (request_id,)).fetchone()
        if not row:
            return json_error("Emergency request not found.", status_code=404)
        return json_success(dict(row))
    finally:
        conn.close()


@emergency_bp.route("/requests/<request_id>/matches", methods=["GET"])
def get_matches_for_request(request_id: str):
    """
    Coordinates multi-source matching for an emergency request:
    1. Queries Inventory Service REST API for stock in matching city & blood group.
    2. Queries User Service REST API for consented candidate community donors.
    Important disclaimer: Automated suggestions are advisory only and require certified clinical verification.
    """
    conn = get_service_db(SERVICE_NAME)
    try:
        req_row = conn.execute("SELECT * FROM emergency_requests WHERE request_id = ?", (request_id,)).fetchone()
        if not req_row:
            return json_error("Emergency request not found.", status_code=404)

        blood_group = req_row["blood_group"]
        city = req_row["city"]

        matching_blood_banks = []
        matching_donors = []

        # 1. Query Inventory Service REST API
        try:
            inv_client = ServiceClient(get_service_url("inventory"), default_timeout=3.0)
            res = inv_client.get(f"/api/inventory/stock?blood_group={blood_group}&city={city}")
            if res.status_code == 200:
                matching_blood_banks = res.json().get("data", [])
        except Exception:
            pass

        # 2. Query User Service REST API for Consented Community Donors
        try:
            user_client = ServiceClient(get_service_url("user"), default_timeout=3.0)
            res = user_client.get(f"/api/users/matching-donors?blood_group={blood_group}&city={city}")
            if res.status_code == 200:
                matching_donors = res.json().get("data", [])
        except Exception:
            pass

        return json_success({
            "request_id": request_id,
            "blood_group": blood_group,
            "city": city,
            "units_required": req_row["units_required"],
            "urgency": req_row["urgency"],
            "blood_bank_stock": matching_blood_banks,
            "consented_donors": matching_donors,
            "clinical_disclaimer": "All donor and inventory suggestions are subject to verified health screening, donor consent, and professional hospital transfusion protocols. BloodConnect does not make automated medical eligibility decisions.",
        })
    finally:
        conn.close()


@emergency_bp.route("/requests/<request_id>/status", methods=["PUT"])
def update_status(request_id: str):
    """Updates request status (Approved, Matching, Partially Fulfilled, Fulfilled, Cancelled)."""
    data = request.get_json(silent=True) or request.form.to_dict()
    status = data.get("status", "").strip()

    if status not in VALID_STATUSES:
        return json_error(f"Invalid status. Allowed: {', '.join(sorted(list(VALID_STATUSES)))}", status_code=400)

    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            conn.execute(
                """
                UPDATE emergency_requests
                SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE request_id = ?
                """,
                (status, request_id),
            )
        return json_success(message=f"Request status updated to '{status}'.")
    finally:
        conn.close()


@emergency_bp.route("/requests/<request_id>/fulfill", methods=["PUT"])
def fulfill_units(request_id: str):
    """Records units fulfilled towards an emergency request."""
    data = request.get_json(silent=True) or request.form.to_dict()
    units_to_add = int(data.get("units", 1))

    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            row = conn.execute("SELECT * FROM emergency_requests WHERE request_id = ?", (request_id,)).fetchone()
            if not row:
                return json_error("Request not found.", status_code=404)

            new_fulfilled = row["units_fulfilled"] + units_to_add
            new_status = "Fulfilled" if new_fulfilled >= row["units_required"] else "Partially Fulfilled"

            conn.execute(
                """
                UPDATE emergency_requests
                SET units_fulfilled = ?, status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE request_id = ?
                """,
                (new_fulfilled, new_status, request_id),
            )

        _emit_audit_log(
            actor_id="STAFF",
            actor_role="hospital_staff",
            action="EMERGENCY_REQUEST_FULFILLED",
            entity_type="EMERGENCY_REQUEST",
            entity_id=request_id,
            details={"units_added": units_to_add, "total_fulfilled": new_fulfilled, "status": new_status},
        )

        return json_success({
            "request_id": request_id,
            "units_fulfilled": new_fulfilled,
            "units_required": row["units_required"],
            "status": new_status,
        }, message="Fulfillment recorded successfully.")
    finally:
        conn.close()


@emergency_bp.route("/health", methods=["GET"])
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
        "service": "emergency-service",
        "database": "connected" if db_ok else "error",
    }), 200 if db_ok else 503
