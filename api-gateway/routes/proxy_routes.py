"""
BloodConnect API Gateway Dynamic Proxy Routing
Dispatches /api/<service>/* requests to internal microservices with token verification,
header normalization, resilient timeouts, and centralized error handling.
"""

import time
from typing import Dict, Any, Tuple
import requests
from flask import Blueprint, request, Response, jsonify, g
from shared.configuration.config import get_service_url, INTERNAL_SERVICE_KEY
from shared.security.tokens import decode_token
from shared.common.response import json_error

proxy_bp = Blueprint("proxy", __name__)

SERVICE_MAP = {
    "auth": "auth",
    "users": "user",
    "user": "user",
    "inventory": "inventory",
    "emergency": "emergency",
    "history": "history",
    "notifications": "notification",
    "notification": "notification",
    "analytics": "analytics",
    "audit": "audit",
}

SERVICE_PREFIX_MAP = {
    "auth": "auth",
    "user": "users",
    "users": "users",
    "inventory": "inventory",
    "emergency": "emergency",
    "history": "history",
    "notification": "notifications",
    "notifications": "notifications",
    "analytics": "analytics",
    "audit": "audit",
}

# In-memory sliding window rate limiter: {ip: [(timestamp, ...)]}
RATE_LIMIT_STORE: Dict[str, list] = {}
RATE_LIMIT_MAX_REQUESTS = 120
RATE_LIMIT_WINDOW_SECONDS = 60


def check_rate_limit(ip: str) -> bool:
    """Enforces basic rate limiting per client IP."""
    now = time.time()
    history = RATE_LIMIT_STORE.get(ip, [])
    # Evict timestamps older than window
    history = [t for t in history if now - t < RATE_LIMIT_WINDOW_SECONDS]
    if len(history) >= RATE_LIMIT_MAX_REQUESTS:
        return False
    history.append(now)
    RATE_LIMIT_STORE[ip] = history
    return True


def forward_request(service_key: str, subpath: str) -> Response:
    """
    Forwards an incoming client request to the targeted internal microservice.
    Injects internal authentication, validates bearer tokens, and normalizes headers.
    """
    client_ip = request.remote_addr or "127.0.0.1"
    if not check_rate_limit(client_ip):
        return jsonify({
            "status": "error",
            "message": "Rate limit exceeded. Maximum 120 requests per minute allowed.",
        }), 429

    service_name = SERVICE_MAP.get(service_key)
    if not service_name:
        return jsonify({"status": "error", "message": f"Unknown microservice target: '{service_key}'"}), 404

    base_url = get_service_url(service_name)
    canonical_prefix = SERVICE_PREFIX_MAP.get(service_key, service_key)
    target_url = f"{base_url}/api/{canonical_prefix}/{subpath.lstrip('/')}"
    if request.query_string:
        target_url = f"{target_url}?{request.query_string.decode('utf-8')}"

    # Prepare forwarding headers
    headers = {
        "X-Service-Auth": INTERNAL_SERVICE_KEY,
        "X-Forwarded-For": client_ip,
    }

    # Pass existing content-type and idempotency keys
    if request.headers.get("Content-Type"):
        headers["Content-Type"] = request.headers.get("Content-Type")
    if request.headers.get("X-Idempotency-Key"):
        headers["X-Idempotency-Key"] = request.headers.get("X-Idempotency-Key")

    # Inspect token and inject authenticated identity headers downstream
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        payload = decode_token(token)
        if payload:
            headers["X-User-ID"] = str(payload.get("sub", ""))
            headers["X-User-Role"] = str(payload.get("role", ""))
            headers["X-User-Email"] = str(payload.get("email", ""))
        headers["Authorization"] = auth_header
    elif "jwt_token" in request.cookies:
        token = request.cookies.get("jwt_token")
        payload = decode_token(token)
        if payload:
            headers["Authorization"] = f"Bearer {token}"
            headers["X-User-ID"] = str(payload.get("sub", ""))
            headers["X-User-Role"] = str(payload.get("role", ""))
            headers["X-User-Email"] = str(payload.get("email", ""))

    # Forward request payload
    data = request.get_data()

    try:
        resp = requests.request(
            method=request.method,
            url=target_url,
            headers=headers,
            data=data,
            timeout=8.0,
            allow_redirects=False,
        )

        # Exclude hop-by-hop headers
        excluded_headers = {"content-encoding", "content-length", "transfer-encoding", "connection"}
        response_headers = [
            (k, v) for k, v in resp.headers.items() if k.lower() not in excluded_headers
        ]

        return Response(resp.content, resp.status_code, response_headers)

    except requests.exceptions.Timeout:
        return jsonify({
            "status": "error",
            "message": f"Gateway timeout: Microservice '{service_name}' did not respond within 8.0s.",
            "service": service_name,
        }), 504
    except requests.exceptions.ConnectionError:
        return jsonify({
            "status": "error",
            "message": f"Service unavailable: Microservice '{service_name}' is currently unreachable at {base_url}.",
            "service": service_name,
        }), 503
    except Exception as exc:
        return jsonify({
            "status": "error",
            "message": f"Gateway proxy failure communicating with '{service_name}': {str(exc)}",
            "service": service_name,
        }), 502


@proxy_bp.route("/<service_key>/<path:subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def proxy_endpoint(service_key: str, subpath: str):
    """Universal ingress proxy handler for all microservices."""
    return forward_request(service_key, subpath)


@proxy_bp.route("/<service_key>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def proxy_root_endpoint(service_key: str):
    """Handles requests without trailing subpath."""
    return forward_request(service_key, "")
