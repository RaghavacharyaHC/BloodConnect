"""
BloodConnect Auth Service API Routes
Handles registration, login, token refresh, revocation, OTP generation, and password resets.
"""

import hashlib
import os
import secrets
import time
from flask import Blueprint, request, jsonify
from shared.common.database import get_service_db
from shared.common.response import json_success, json_error
from shared.security.passwords import hash_password, verify_password
from shared.security.tokens import create_token, decode_token, revoke_token
from shared.configuration.config import get_service_url
from shared.common.client import ServiceClient

auth_bp = Blueprint("auth", __name__)
SERVICE_NAME = "auth"
VALID_ROLES = {"donor", "patient", "blood_bank_staff", "hospital_staff"}


def _emit_audit_log(actor_id: str, actor_role: str, action: str, entity_type: str, entity_id: str, details: dict):
    """Best-effort dispatch of audit events to Audit Service."""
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
        # Non-blocking: audit failure does not crash auth
        pass


@auth_bp.route("/register", methods=["POST"])
def register():
    """
    User registration endpoint.
    Permitted roles: donor, patient, blood_bank_staff, hospital_staff.
    Public administrator registration is explicitly forbidden.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    role = data.get("role", "donor").strip().lower()

    if not email or "@" not in email:
        return json_error("Valid email address is mandatory.", status_code=400)
    if not password or len(password) < 6:
        return json_error("Password must be at least 6 characters long.", status_code=400)

    # Strictly prohibit public administrator registration
    if role == "admin" or role == "administrator":
        return json_error("Public administrator registration is prohibited. Admin accounts must be provisioned internally.", status_code=403)

    if role not in VALID_ROLES:
        return json_error(f"Invalid account type. Allowed types: {', '.join(sorted(list(VALID_ROLES)))}", status_code=400)

    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            existing = conn.execute("SELECT id FROM auth_users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
            if existing:
                return json_error("An account with this email address already exists.", status_code=409)

            user_id = f"USR-{secrets.token_hex(6).upper()}"
            pw_hash = hash_password(password)

            conn.execute(
                """
                INSERT INTO auth_users (user_id, email, password_hash, role, is_active, email_verified)
                VALUES (?, ?, ?, ?, 1, 0)
                """,
                (user_id, email, pw_hash, role),
            )

        _emit_audit_log(
            actor_id=user_id,
            actor_role=role,
            action="USER_REGISTERED",
            entity_type="AUTH_USER",
            entity_id=user_id,
            details={"email": email, "role": role},
        )

        # Generate initial tokens
        access_token = create_token({"sub": user_id, "email": email, "role": role}, expires_in_seconds=3600)
        refresh_token = secrets.token_urlsafe(48)
        refresh_hash = hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()

        with conn:
            conn.execute(
                """
                INSERT INTO refresh_tokens (token_hash, user_id, expires_at, revoked)
                VALUES (?, ?, ?, 0)
                """,
                (refresh_hash, user_id, int(time.time()) + 7 * 86400),
            )

        return json_success({
            "user_id": user_id,
            "email": email,
            "role": role,
            "access_token": access_token,
            "refresh_token": refresh_token,
        }, message="Registration successful.", status_code=201)
    finally:
        conn.close()


@auth_bp.route("/login", methods=["POST"])
def login():
    """
    User login endpoint. Authenticates against hashed credentials.
    Returns signed access and refresh tokens.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return json_error("Email and password are required.", status_code=400)

    conn = get_service_db(SERVICE_NAME)
    try:
        user = conn.execute("SELECT * FROM auth_users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
        if not user or not verify_password(user["password_hash"], password):
            return json_error("Invalid email or password.", status_code=401)

        if not user["is_active"]:
            return json_error("This account has been deactivated. Please contact support.", status_code=403)

        user_id = user["user_id"]
        role = user["role"]

        access_token = create_token({"sub": user_id, "email": email, "role": role}, expires_in_seconds=3600)
        refresh_token = secrets.token_urlsafe(48)
        refresh_hash = hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()

        with conn:
            conn.execute(
                """
                INSERT INTO refresh_tokens (token_hash, user_id, expires_at, revoked)
                VALUES (?, ?, ?, 0)
                """,
                (refresh_hash, user_id, int(time.time()) + 7 * 86400),
            )

        _emit_audit_log(
            actor_id=user_id,
            actor_role=role,
            action="USER_LOGIN_SUCCESS",
            entity_type="AUTH_USER",
            entity_id=user_id,
            details={"email": email},
        )

        return json_success({
            "user_id": user_id,
            "email": email,
            "role": role,
            "access_token": access_token,
            "refresh_token": refresh_token,
        }, message="Login successful.")
    finally:
        conn.close()


@auth_bp.route("/refresh", methods=["POST"])
def refresh():
    """Exchanges a valid refresh token for a fresh access token."""
    data = request.get_json(silent=True) or request.form.to_dict()
    token = data.get("refresh_token", "").strip()

    if not token:
        return json_error("Refresh token is required.", status_code=400)

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    conn = get_service_db(SERVICE_NAME)
    try:
        record = conn.execute(
            """
            SELECT * FROM refresh_tokens
            WHERE token_hash = ? AND revoked = 0 AND expires_at > ?
            """,
            (token_hash, int(time.time())),
        ).fetchone()

        if not record:
            return json_error("Invalid or expired refresh token.", status_code=401)

        user = conn.execute("SELECT * FROM auth_users WHERE user_id = ?", (record["user_id"],)).fetchone()
        if not user or not user["is_active"]:
            return json_error("User associated with token is no longer active.", status_code=403)

        new_access_token = create_token({"sub": user["user_id"], "email": user["email"], "role": user["role"]}, expires_in_seconds=3600)
        return json_success({"access_token": new_access_token}, message="Token refreshed successfully.")
    finally:
        conn.close()


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Revokes access or refresh tokens upon sign out."""
    auth_header = request.headers.get("Authorization", "")
    token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
    if token:
        revoke_token(token)

    data = request.get_json(silent=True) or {}
    refresh_tok = data.get("refresh_token", "").strip()
    if refresh_tok:
        r_hash = hashlib.sha256(refresh_tok.encode("utf-8")).hexdigest()
        conn = get_service_db(SERVICE_NAME)
        try:
            with conn:
                conn.execute("UPDATE refresh_tokens SET revoked = 1 WHERE token_hash = ?", (r_hash,))
        finally:
            conn.close()

    return json_success(message="Logged out successfully.")


@auth_bp.route("/otp/generate", methods=["POST"])
def generate_otp():
    """
    Generates a cryptographically secure 6-digit OTP code with 10-minute validity.
    Stores only the SHA256 hash. Triggers Notification Service dispatch.
    Production OTPs are NEVER returned in response or logged.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    email = data.get("email", "").strip().lower()
    purpose = data.get("purpose", "EMAIL_VERIFY").strip().upper()

    if not email:
        return json_error("Email is required.", status_code=400)

    conn = get_service_db(SERVICE_NAME)
    try:
        user = conn.execute("SELECT user_id FROM auth_users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
        user_id = user["user_id"] if user else f"PENDING-{secrets.token_hex(4).upper()}"

        raw_otp = f"{secrets.randbelow(900000) + 100000}"  # 6-digit number
        otp_hash = hashlib.sha256(raw_otp.encode("utf-8")).hexdigest()
        expires_at = int(time.time()) + 600  # 10 minutes

        with conn:
            conn.execute(
                """
                INSERT INTO otp_codes (user_id, code_hash, purpose, expires_at, is_used)
                VALUES (?, ?, ?, ?, 0)
                """,
                (user_id, otp_hash, purpose, expires_at),
            )

        # Dispatch via Notification Service
        try:
            notif_client = ServiceClient(get_service_url("notification"), default_timeout=2.0)
            notif_client.post("/api/notifications/dispatch", json_data={
                "recipient": email,
                "notification_type": "OTP",
                "subject": f"Your BloodConnect Verification Code ({purpose})",
                "body": f"Your BloodConnect security code is: {raw_otp}. Valid for 10 minutes. Do not share this code.",
                "metadata": {"otp_purpose": purpose},
            })
        except Exception:
            pass

        return json_success(message="Verification code dispatched to your email.")
    finally:
        conn.close()


@auth_bp.route("/otp/verify", methods=["POST"])
def verify_otp():
    """Validates submitted OTP code against active hash."""
    data = request.get_json(silent=True) or request.form.to_dict()
    email = data.get("email", "").strip().lower()
    code = data.get("code", "").strip()
    purpose = data.get("purpose", "EMAIL_VERIFY").strip().upper()

    if not email or not code:
        return json_error("Email and OTP code are required.", status_code=400)

    code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    conn = get_service_db(SERVICE_NAME)
    try:
        user = conn.execute("SELECT user_id FROM auth_users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
        if not user:
            return json_error("Account not found.", status_code=404)

        record = conn.execute(
            """
            SELECT id FROM otp_codes
            WHERE user_id = ? AND code_hash = ? AND purpose = ? AND is_used = 0 AND expires_at > ?
            ORDER BY id DESC LIMIT 1
            """,
            (user["user_id"], code_hash, purpose, int(time.time())),
        ).fetchone()

        if not record:
            return json_error("Invalid or expired verification code.", status_code=400)

        with conn:
            conn.execute("UPDATE otp_codes SET is_used = 1 WHERE id = ?", (record["id"],))
            if purpose == "EMAIL_VERIFY":
                conn.execute("UPDATE auth_users SET email_verified = 1 WHERE user_id = ?", (user["user_id"],))

        return json_success(message="Code verified successfully.")
    finally:
        conn.close()


@auth_bp.route("/password-reset", methods=["POST"])
def reset_password():
    """Resets user password after OTP verification."""
    data = request.get_json(silent=True) or request.form.to_dict()
    email = data.get("email", "").strip().lower()
    code = data.get("code", "").strip()
    new_password = data.get("new_password", "")

    if not email or not code or not new_password or len(new_password) < 6:
        return json_error("Valid email, verification code, and new password (min 6 chars) required.", status_code=400)

    code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    conn = get_service_db(SERVICE_NAME)
    try:
        user = conn.execute("SELECT user_id FROM auth_users WHERE LOWER(email) = LOWER(?)", (email,)).fetchone()
        if not user:
            return json_error("Account not found.", status_code=404)

        record = conn.execute(
            """
            SELECT id FROM otp_codes
            WHERE user_id = ? AND code_hash = ? AND purpose = 'PASSWORD_RESET' AND is_used = 0 AND expires_at > ?
            ORDER BY id DESC LIMIT 1
            """,
            (user["user_id"], code_hash, int(time.time())),
        ).fetchone()

        if not record:
            return json_error("Invalid or expired reset code.", status_code=400)

        new_hash = hash_password(new_password)
        with conn:
            conn.execute("UPDATE otp_codes SET is_used = 1 WHERE id = ?", (record["id"],))
            conn.execute("UPDATE auth_users SET password_hash = ? WHERE user_id = ?", (new_hash, user["user_id"]))

        _emit_audit_log(
            actor_id=user["user_id"],
            actor_role="user",
            action="PASSWORD_RESET_SUCCESS",
            entity_type="AUTH_USER",
            entity_id=user["user_id"],
            details={"email": email},
        )

        return json_success(message="Password reset successfully. You may now log in.")
    finally:
        conn.close()


@auth_bp.route("/verify-token", methods=["GET"])
def verify_token_endpoint():
    """Decodes and cryptographically validates token."""
    auth_header = request.headers.get("Authorization", "")
    token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
    if not token:
        return json_error("Token required.", status_code=401)

    payload = decode_token(token)
    if not payload:
        return json_error("Invalid or expired token.", status_code=401)

    return json_success(payload)


@auth_bp.route("/health", methods=["GET"])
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
        "service": "auth-service",
        "database": "connected" if db_ok else "error",
    }), 200 if db_ok else 503
