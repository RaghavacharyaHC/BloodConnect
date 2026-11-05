"""
BloodConnect Shared Configuration Module
Centralized configuration, environment variable loader, and service discovery registry.
"""

import os
from typing import Dict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Default service ports
DEFAULT_PORTS: Dict[str, int] = {
    "gateway": 5000,
    "auth": 5001,
    "user": 5002,
    "inventory": 5003,
    "emergency": 5004,
    "history": 5005,
    "notification": 5006,
    "analytics": 5007,
    "audit": 5008,
}

INSECURE_DEV_SECRET = "bloodconnect-dev-insecure-secret-key-change-in-production"
INTERNAL_SERVICE_KEY = os.environ.get("INTERNAL_SERVICE_KEY", "bloodconnect-internal-cluster-key-2026")


def get_secret_key() -> str:
    """
    Returns and validates the secret key for signing tokens and sessions.
    Enforces high-entropy keys in production environments.
    """
    is_prod = (
        os.environ.get("FLASK_ENV") == "production"
        or os.environ.get("VERCEL") is not None
        or os.environ.get("FLASK_DEBUG") == "0"
    )
    key = os.environ.get("SECRET_KEY", "").strip()

    if is_prod:
        if not key or key in (INSECURE_DEV_SECRET, "secret", "changeme"):
            raise RuntimeError(
                "CRITICAL SECURITY ERROR: SECRET_KEY environment variable is mandatory "
                "and must be a secure, non-default string of at least 16 characters in production."
            )
        if len(key) < 16:
            raise RuntimeError("CRITICAL SECURITY ERROR: SECRET_KEY must be at least 16 characters in production.")
        return key

    return key or INSECURE_DEV_SECRET


def get_service_url(service_name: str) -> str:
    """
    Returns the resolved URL for an internal microservice.
    Supports environment variable overrides (e.g. AUTH_SERVICE_URL).
    """
    env_var_name = f"{service_name.upper().replace('-', '_')}_SERVICE_URL"
    custom_url = os.environ.get(env_var_name, "").strip()
    if custom_url:
        return custom_url.rstrip("/")

    # Default to localhost with mapped default port
    port = DEFAULT_PORTS.get(service_name.lower().replace("-service", ""), 5000)
    return f"http://127.0.0.1:{port}"


def get_gateway_url() -> str:
    """Returns the base public gateway URL."""
    return os.environ.get("GATEWAY_URL", os.environ.get("PUBLIC_BASE_URL", f"http://127.0.0.1:{DEFAULT_PORTS['gateway']}")).rstrip("/")
