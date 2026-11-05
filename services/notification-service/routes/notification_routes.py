"""
BloodConnect Notification Service API Routes
Handles email verification, OTP dispatch, emergency broadcasts, and stock alerts.
Supports production SMTP and safe simulated development mode.
"""

import os
import smtplib
import secrets
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import Blueprint, request, jsonify
from shared.common.database import get_service_db
from shared.common.response import json_success, json_error
from models.db import SERVICE_NAME

notification_bp = Blueprint("notifications", __name__)


def _send_smtp_email(to_email: str, subject: str, body: str) -> bool:
    """Attempts delivery via configured SMTP server if credentials are provided."""
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_port = int(os.environ.get("SMTP_PORT", 587))
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()

    if not smtp_host or not smtp_user:
        return False  # Fall back to simulated mode

    try:
        msg = MIMEMultipart()
        msg["From"] = smtp_user
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(smtp_host, smtp_port, timeout=5) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True
    except Exception:
        return False


@notification_bp.route("/dispatch", methods=["POST"])
def dispatch_notification():
    """
    Dispatches or safely simulates notifications.
    Masks sensitive values (such as OTPs) from public logging.
    """
    data = request.get_json(silent=True) or request.form.to_dict()
    recipient = data.get("recipient", "").strip()
    notification_type = data.get("notification_type", "GENERAL").strip()
    subject = data.get("subject", "BloodConnect Notification").strip()
    body = data.get("body", "").strip()
    channel = data.get("channel", "EMAIL").strip().upper()

    if not recipient or not body:
        return json_error("Recipient and message body are mandatory.", status_code=400)

    # Attempt real SMTP or simulated mode
    sent_via_smtp = _send_smtp_email(recipient, subject, body)
    dispatch_status = "SENT" if sent_via_smtp else "SIMULATED"

    # Sanitize body for storage if it contains production OTPs
    sanitized_body = body
    if notification_type == "OTP":
        # Keep internal log clean without exposing raw token to public logs
        sanitized_body = "Your BloodConnect security code has been generated. (Protected in dispatch logs)"

    notification_id = f"NOTIF-{secrets.token_hex(5).upper()}"
    conn = get_service_db(SERVICE_NAME)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO notifications (
                    notification_id, recipient, channel, subject, body, status, notification_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (notification_id, recipient, channel, subject, sanitized_body, dispatch_status, notification_type),
            )

        return json_success({
            "notification_id": notification_id,
            "status": dispatch_status,
            "channel": channel,
            "mode": "live_smtp" if sent_via_smtp else "safe_simulated",
        }, message="Notification dispatched successfully.", status_code=201)
    finally:
        conn.close()


@notification_bp.route("/logs", methods=["GET"])
def list_notifications():
    """Returns recent notification logs for administrative inspection."""
    recipient = request.args.get("recipient", "").strip()
    notif_type = request.args.get("type", "").strip()

    conn = get_service_db(SERVICE_NAME)
    try:
        query = "SELECT id, notification_id, recipient, channel, subject, status, notification_type, created_at FROM notifications WHERE 1=1"
        params = []
        if recipient:
            query += " AND LOWER(recipient) LIKE LOWER(?)"
            params.append(f"%{recipient}%")
        if notif_type:
            query += " AND notification_type = ?"
            params.append(notif_type)

        query += " ORDER BY id DESC LIMIT 50"
        rows = conn.execute(query, params).fetchall()
        return json_success([dict(r) for r in rows])
    finally:
        conn.close()


@notification_bp.route("/health", methods=["GET"])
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
        "service": "notification-service",
        "database": "connected" if db_ok else "error",
    }), 200 if db_ok else 503
