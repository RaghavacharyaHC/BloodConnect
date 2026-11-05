"""
BloodConnect Authorization & Security Decorators
Enforces role-based access control (RBAC) and internal service authentication.
"""

from functools import wraps
from typing import List, Optional, Union
from flask import request, g
from shared.configuration.config import INTERNAL_SERVICE_KEY
from shared.security.tokens import decode_token
from shared.common.response import json_error


def require_auth(allowed_roles: Optional[Union[List[str], str]] = None):
    """
    Decorator requiring a valid JWT Bearer token.
    Optionally checks if the user possesses one of the allowed_roles.
    """
    if isinstance(allowed_roles, str):
        allowed_roles = [allowed_roles]

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            auth_header = request.headers.get("Authorization", "").strip()
            token = None
            if auth_header.startswith("Bearer "):
                token = auth_header[7:].strip()
            elif "jwt_token" in request.cookies:
                token = request.cookies.get("jwt_token")

            if not token:
                return json_error("Authentication token required.", status_code=401)

            payload = decode_token(token)
            if not payload:
                return json_error("Invalid, expired, or revoked authentication token.", status_code=401)

            user_role = payload.get("role", "").lower()
            if allowed_roles and user_role not in [r.lower() for r in allowed_roles]:
                return json_error(
                    f"Forbidden: Access restricted to roles: {', '.join(allowed_roles)}. Your role is '{user_role}'.",
                    status_code=403,
                )

            # Store current user in Flask context
            g.current_user = payload
            g.user_id = payload.get("sub")
            g.user_role = user_role
            g.user_email = payload.get("email")

            return fn(*args, **kwargs)
        return wrapper
    return decorator


def require_internal_auth(fn):
    """
    Decorator requiring requests to carry the valid internal service authentication key.
    Used to secure internal microservice endpoints.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        service_key = request.headers.get("X-Service-Auth", "").strip()
        if service_key != INTERNAL_SERVICE_KEY:
            # Allow gateway-authenticated users or valid internal key
            auth_header = request.headers.get("Authorization", "").strip()
            if auth_header.startswith("Bearer "):
                payload = decode_token(auth_header[7:].strip())
                if payload:
                    g.current_user = payload
                    g.user_id = payload.get("sub")
                    g.user_role = payload.get("role")
                    return fn(*args, **kwargs)
            return json_error("Unauthorized: Valid internal service key or user token required.", status_code=401)
        return fn(*args, **kwargs)
    return wrapper
