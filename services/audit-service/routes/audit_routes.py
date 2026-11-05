"""
BloodConnect Audit Service API Routes
Maintains an append-only compliance and security ledger.
Strictly strips secrets, protects log immutability, and provides administrative querying.
"""

import json
import secrets
from flask import Blueprint, request, jsonify
from shared.common.database import get_service_db
from shared.common.response import json_success, json_error
from models.db import SERVICE_NAME

audit_bp = Blueprint("audit", __name__)
SENSITIVE_KEYS = {"password", "password_hash", "token", "access_token", "refresh_token", "otp", "secret", "secret_key"}


def _sanitize_details(details: dict) -> dict:
    """Recursively redacts any sensitive keys from audit details."""
    clean = {}
    for k, v in details.items():
        if k.lower() in SENSITIVE_KEYS or any(s in k.lower() for s in ("password", "token", "secret", "otp")):
            clean[k] = "[REDACTED]"
        elif isinstance(v, dict):
            clean[k] = _sanitize_details(v)
        else:
            clean[k] = v
    return clean


@audit_bp.route("/logs", methods=["POST"])
def record_log():
    """
    Appends an immutable audit event to the ledger.
    Guarantees no sensitive credentials or tokens enter persistent logs.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    actor_id = data.get("actor_id", "SYSTEM").strip()
    actor_role = data.get("actor_role", "system").strip()
    action = data.get("action", "").strip()
    entity_type = data.get("entity_type", "").strip()
    entity_id = data.get("entity_id", "").strip()
    raw_details = data.get("details", {})
    ip_address = data.get("ip_address", request.remote_addr or "127.0.0.1")

    if not action or not entity_type or not entity_id:
        return json_error("Action, entity type, and entity ID are mandatory.", status_code=400)

    # Sanitize details
    sanitized = _sanitize_details(raw_details if isinstance(raw_details, dict) else {})
    details_str = json.dumps(sanitized)

    log_id = f"AUD-{secrets.token_hex(6).upper()}"
    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO audit_logs (
                    log_id, actor_id, actor_role, action, entity_type,
                    entity_id, details_json, ip_address
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (log_id, actor_id, actor_role, action, entity_type, entity_id, details_str, ip_address),
            )
        return json_success({"log_id": log_id}, message="Audit record saved.", status_code=201)
    finally:
        conn.close()


@audit_bp.route("/logs", methods=["GET"])
def query_logs():
    """Queries audit trails for administrative and compliance review."""
    actor_id = request.args.get("actor_id", "").strip()
    action = request.args.get("action", "").strip()
    entity_type = request.args.get("entity_type", "").strip()
    limit = min(int(request.args.get("limit", 100)), 500)

    conn = get_service_db(SERVICE_NAME)
    try:
        query = "SELECT * FROM audit_logs WHERE 1=1"
        params = []
        if actor_id:
            query += " AND actor_id = ?"
            params.append(actor_id)
        if action:
            query += " AND action = ?"
            params.append(action)
        if entity_type:
            query += " AND entity_type = ?"
            params.append(entity_type)

        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        rows = conn.execute(query, params).fetchall()
        results = []
        for r in rows:
            item = dict(r)
            try:
                item["details"] = json.loads(item.get("details_json", "{}"))
            except Exception:
                item["details"] = {}
            results.append(item)

        return json_success(results)
    finally:
        conn.close()


@audit_bp.route("/health", methods=["GET"])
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
        "service": "audit-service",
        "database": "connected" if db_ok else "error",
    }), 200 if db_ok else 503
