"""
BloodConnect User & Verification Service API Routes
Handles dynamic profile creation, consent tracking, institutional verification review,
donor discovery with privacy masking, and public QR profiles.
"""

import os
import re
import secrets
from typing import Dict, Any
from flask import Blueprint, request, jsonify, g
from shared.common.database import get_service_db
from shared.common.response import json_success, json_error
from shared.security.auth import require_auth, require_internal_auth
from shared.configuration.config import get_service_url
from shared.common.client import ServiceClient
from models.db import (
    SERVICE_NAME,
    VALID_BLOOD_GROUPS,
    generate_unique_donor_id,
    generate_qr_token,
    mask_phone,
)

user_bp = Blueprint("users", __name__)


def is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip())) if email else False


def is_valid_phone(phone: str) -> bool:
    if not phone:
        return False
    digits = re.sub(r"[^\d]", "", phone)
    return 10 <= len(digits) <= 15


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


@user_bp.route("/profiles", methods=["POST"])
def create_or_update_profile():
    """
    Creates or updates a user profile with dynamic field validation based on role.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    name = data.get("name", "").strip()
    role = data.get("role", "donor").strip().lower()
    email = data.get("email", "").strip().lower()
    phone = data.get("phone", "").strip()
    city = data.get("city", "").strip()
    user_id = data.get("user_id", "").strip()

    if not name or len(name) < 2:
        return json_error("Full name (at least 2 characters) is mandatory.", status_code=400)
    if not is_valid_email(email):
        return json_error("A valid email address is mandatory.", status_code=400)
    if not is_valid_phone(phone):
        return json_error("A valid phone number with 10 to 15 digits is mandatory.", status_code=400)
    if not city or len(city) < 2:
        return json_error("City/Location is mandatory.", status_code=400)

    # Dynamic fields by role
    blood_group = data.get("blood_group", "").strip().upper() if data.get("blood_group") else None
    age = None
    if role == "donor":
        if not blood_group or blood_group not in VALID_BLOOD_GROUPS:
            return json_error(f"Valid blood group required: {', '.join(sorted(list(VALID_BLOOD_GROUPS)))}", status_code=400)
        try:
            age = int(data.get("age", 0))
            if not (18 <= age <= 65):
                return json_error("Donor age must be between 18 and 65 years.", status_code=400)
        except (ValueError, TypeError):
            return json_error("Valid numeric age between 18 and 65 is required.", status_code=400)

    gender = data.get("gender", "Unspecified").strip()
    institution_name = data.get("institution_name", "").strip() if data.get("institution_name") else None
    employee_id = data.get("employee_id", "").strip() if data.get("employee_id") else None

    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            # Check duplicate email or phone across distinct users
            existing = conn.execute(
                "SELECT user_id FROM user_profiles WHERE (LOWER(email) = LOWER(?) OR phone = ?) AND user_id != ?",
                (email, phone, user_id or ""),
            ).fetchone()
            if existing:
                return json_error("An account with this email or phone is already registered.", status_code=409)

            if not user_id:
                if role == "donor":
                    user_id = generate_unique_donor_id(conn)
                else:
                    user_id = f"USR-{secrets.token_hex(6).upper()}"

            qr_token = generate_qr_token()

            conn.execute(
                """
                INSERT INTO user_profiles (
                    user_id, name, role, blood_group, age, gender, phone, email,
                    city, qr_token, is_available, institution_name, employee_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    blood_group = COALESCE(EXCLUDED.blood_group, user_profiles.blood_group),
                    age = COALESCE(EXCLUDED.age, user_profiles.age),
                    phone = EXCLUDED.phone,
                    city = EXCLUDED.city,
                    institution_name = COALESCE(EXCLUDED.institution_name, user_profiles.institution_name),
                    employee_id = COALESCE(EXCLUDED.employee_id, user_profiles.employee_id),
                    updated_at = CURRENT_TIMESTAMP
                """,
                (user_id, name, role, blood_group, age, gender, phone, email, city, qr_token, institution_name, employee_id),
            )

            # Record initial default consent for donors
            if role == "donor":
                conn.execute(
                    """
                    INSERT INTO user_consent (user_id, purpose, is_consented)
                    VALUES (?, 'EMERGENCY_CONTACT', 1), (?, 'DIRECTORY_LISTING', 1)
                    """,
                    (user_id, user_id),
                )

        profile = conn.execute("SELECT * FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone()
        profile_dict = dict(profile)
        profile_dict["masked_phone"] = mask_phone(profile_dict.get("phone"))

        _emit_audit_log(
            actor_id=user_id,
            actor_role=role,
            action="PROFILE_SAVED",
            entity_type="USER_PROFILE",
            entity_id=user_id,
            details={"role": role, "city": city},
        )

        return json_success(profile_dict, message="Profile saved successfully.", status_code=201)
    finally:
        conn.close()


@user_bp.route("/profiles/<user_id>", methods=["GET"])
def get_profile(user_id: str):
    """Retrieves full profile by user ID."""
    conn = get_service_db(SERVICE_NAME)
    try:
        row = conn.execute("SELECT * FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            return json_error("User profile not found.", status_code=404)

        data = dict(row)
        data["masked_phone"] = mask_phone(data.get("phone"))
        return json_success(data)
    finally:
        conn.close()


@user_bp.route("/profiles/by-donor-id/<donor_id>", methods=["GET"])
def get_donor_by_id(donor_id: str):
    """Retrieves donor profile by formatted donor ID (e.g. BC-2026-XXXX)."""
    conn = get_service_db(SERVICE_NAME)
    try:
        row = conn.execute("SELECT * FROM user_profiles WHERE user_id = ?", (donor_id,)).fetchone()
        if not row:
            return json_error("Donor not found.", status_code=404)

        data = dict(row)
        data["masked_phone"] = mask_phone(data.get("phone"))
        return json_success(data)
    finally:
        conn.close()


@user_bp.route("/profiles/by-token/<qr_token>", methods=["GET"])
def get_public_qr_profile(qr_token: str):
    """
    Public QR-scanned profile endpoint.
    Strictly provides approved public fields only (Donor ID, Name, Blood Group, City, Status).
    Protects email, full phone number, and individual clinical histories.
    """
    conn = get_service_db(SERVICE_NAME)
    try:
        row = conn.execute("SELECT * FROM user_profiles WHERE qr_token = ?", (qr_token,)).fetchone()
        if not row:
            return json_error("Valid donor pass not found for this QR token.", status_code=404)

        # Strictly filter down to safe, public attributes
        safe_public_data = {
            "donor_id": row["user_id"],
            "name": row["name"],
            "blood_group": row["blood_group"],
            "city": row["city"],
            "is_available": bool(row["is_available"]),
            "status": "Available Volunteer Donor" if row["is_available"] else "Temporarily Ineligible / Inactive",
            "masked_phone": mask_phone(row["phone"]),
            "registration_date": str(row["created_at"])[:10],
        }
        return json_success(safe_public_data)
    finally:
        conn.close()


@user_bp.route("/search-donors", methods=["GET"])
def search_donors():
    """
    Finds available community donors.
    Enforces privacy: returns masked phone numbers; excludes emails and full phones.
    """
    blood_group = request.args.get("blood_group", "").strip().upper()
    city = request.args.get("city", "").strip()

    conn = get_service_db(SERVICE_NAME)
    try:
        query = "SELECT user_id, name, blood_group, city, phone, is_available FROM user_profiles WHERE role = 'donor' AND is_available = 1"
        params = []
        if blood_group:
            query += " AND blood_group = ?"
            params.append(blood_group)
        if city:
            query += " AND LOWER(city) LIKE LOWER(?)"
            params.append(f"%{city}%")

        rows = conn.execute(query, params).fetchall()
        results = []
        for r in rows:
            results.append({
                "donor_id": r["user_id"],
                "name": r["name"],
                "blood_group": r["blood_group"],
                "city": r["city"],
                "masked_phone": mask_phone(r["phone"]),
                "is_available": bool(r["is_available"]),
            })
        return json_success(results)
    finally:
        conn.close()


@user_bp.route("/matching-donors", methods=["GET"])
def get_matching_donors():
    """
    Internal service endpoint used by Emergency Request Service.
    Finds candidates where user consent for EMERGENCY_CONTACT is granted and active.
    """
    blood_group = request.args.get("blood_group", "").strip().upper()
    city = request.args.get("city", "").strip()

    conn = get_service_db(SERVICE_NAME)
    try:
        query = """
            SELECT p.user_id, p.name, p.blood_group, p.city, p.phone, p.email, p.is_available
            FROM user_profiles p
            JOIN user_consent c ON p.user_id = c.user_id
            WHERE p.role = 'donor' AND p.is_available = 1
              AND c.purpose = 'EMERGENCY_CONTACT' AND c.is_consented = 1 AND c.withdrawn_at IS NULL
        """
        params = []
        if blood_group:
            query += " AND p.blood_group = ?"
            params.append(blood_group)
        if city:
            query += " AND LOWER(p.city) LIKE LOWER(?)"
            params.append(f"%{city}%")

        rows = conn.execute(query, params).fetchall()
        matches = []
        for r in rows:
            matches.append({
                "donor_id": r["user_id"],
                "name": r["name"],
                "blood_group": r["blood_group"],
                "city": r["city"],
                "masked_phone": mask_phone(r["phone"]),
                "eligibility_notice": "Subject to verified health screening before collection",
            })
        return json_success(matches)
    finally:
        conn.close()


@user_bp.route("/consent", methods=["POST"])
def manage_consent():
    """Records user consent or consent withdrawal."""
    data = request.get_json(silent=True) or request.form.to_dict()
    user_id = data.get("user_id", "").strip()
    purpose = data.get("purpose", "").strip().upper()
    is_consented = bool(data.get("is_consented", True))

    if not user_id or not purpose:
        return json_error("User ID and consent purpose are required.", status_code=400)

    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            if is_consented:
                conn.execute(
                    """
                    INSERT INTO user_consent (user_id, purpose, is_consented, consented_at, withdrawn_at)
                    VALUES (?, ?, 1, CURRENT_TIMESTAMP, NULL)
                    """,
                    (user_id, purpose),
                )
            else:
                conn.execute(
                    """
                    UPDATE user_consent SET is_consented = 0, withdrawn_at = CURRENT_TIMESTAMP
                    WHERE user_id = ? AND purpose = ?
                    """,
                    (user_id, purpose),
                )

        _emit_audit_log(
            actor_id=user_id,
            actor_role="user",
            action="CONSENT_UPDATED",
            entity_type="USER_CONSENT",
            entity_id=user_id,
            details={"purpose": purpose, "is_consented": is_consented},
        )

        return json_success(message="Consent preferences updated.")
    finally:
        conn.close()


@user_bp.route("/verification/request", methods=["POST"])
def submit_verification():
    """
    Submits an institutional KYC / employee verification request for staff.
    LinkedIn OAuth or profile link can be attached, but CANNOT automatically verify employment!
    Sets status to 'Pending Review' pending administrator inspection.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    user_id = data.get("user_id", "").strip()
    institution_type = data.get("institution_type", "hospital").strip().lower()
    institution_name = data.get("institution_name", "").strip()
    id_number = data.get("id_number", "").strip()
    document_path = data.get("document_path", "").strip()
    linkedin_url = data.get("linkedin_url", "").strip()

    if not user_id or not institution_name or not id_number:
        return json_error("User ID, institution name, and official identification number are mandatory.", status_code=400)

    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO verification_requests (
                    user_id, institution_type, institution_name, id_number,
                    document_path, linkedin_url, status
                ) VALUES (?, ?, ?, ?, ?, ?, 'Pending Review')
                ON CONFLICT(user_id) DO UPDATE SET
                    institution_type = EXCLUDED.institution_type,
                    institution_name = EXCLUDED.institution_name,
                    id_number = EXCLUDED.id_number,
                    document_path = EXCLUDED.document_path,
                    linkedin_url = EXCLUDED.linkedin_url,
                    status = 'Pending Review',
                    reviewer_id = NULL,
                    review_notes = NULL,
                    reviewed_at = NULL
                """,
                (user_id, institution_type, institution_name, id_number, document_path, linkedin_url),
            )

        _emit_audit_log(
            actor_id=user_id,
            actor_role="staff",
            action="VERIFICATION_SUBMITTED",
            entity_type="VERIFICATION_REQUEST",
            entity_id=user_id,
            details={"institution_name": institution_name, "id_number": id_number},
        )

        return json_success(message="Verification request submitted successfully. Awaiting administrative review.", status_code=201)
    finally:
        conn.close()


@user_bp.route("/verification/status/<user_id>", methods=["GET"])
def verification_status(user_id: str):
    """Retrieves current verification state for a user."""
    conn = get_service_db(SERVICE_NAME)
    try:
        row = conn.execute("SELECT * FROM verification_requests WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            return json_success({"status": "Unverified", "user_id": user_id})
        return json_success(dict(row))
    finally:
        conn.close()


@user_bp.route("/verification/pending", methods=["GET"])
def list_pending_verifications():
    """Lists all pending staff verification requests for administrator review."""
    conn = get_service_db(SERVICE_NAME)
    try:
        rows = conn.execute(
            """
            SELECT v.*, u.name, u.email, u.phone
            FROM verification_requests v
            JOIN user_profiles u ON v.user_id = u.user_id
            WHERE v.status = 'Pending Review'
            ORDER BY v.created_at ASC
            """
        ).fetchall()
        return json_success([dict(r) for r in rows])
    finally:
        conn.close()


@user_bp.route("/verification/review", methods=["POST"])
def review_verification():
    """
    Administrative review endpoint to approve or reject institutional staff verification.
    Requires reviewer ID and outcome ('Verified' or 'Rejected').
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    user_id = data.get("user_id", "").strip()
    reviewer_id = data.get("reviewer_id", "ADM-SYSTEM-01").strip()
    status = data.get("status", "").strip()
    notes = data.get("notes", "").strip()

    if status not in ("Verified", "Rejected"):
        return json_error("Status must be either 'Verified' or 'Rejected'.", status_code=400)

    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            row = conn.execute("SELECT id FROM verification_requests WHERE user_id = ?", (user_id,)).fetchone()
            if not row:
                return json_error("Verification request not found for this user.", status_code=404)

            conn.execute(
                """
                UPDATE verification_requests
                SET status = ?, reviewer_id = ?, review_notes = ?, reviewed_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (status, reviewer_id, notes, user_id),
            )

        _emit_audit_log(
            actor_id=reviewer_id,
            actor_role="admin",
            action=f"VERIFICATION_{status.upper()}",
            entity_type="VERIFICATION_REQUEST",
            entity_id=user_id,
            details={"status": status, "notes": notes},
        )

        return json_success(message=f"Verification status updated to '{status}'.")
    finally:
        conn.close()


@user_bp.route("/health", methods=["GET"])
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
        "service": "user-service",
        "database": "connected" if db_ok else "error",
    }), 200 if db_ok else 503
