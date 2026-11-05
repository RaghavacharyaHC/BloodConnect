"""
BloodConnect Cryptographic Token Management
Implements standard HMAC-SHA256 Signed JSON Web Tokens (JWT) for secure authentication.
Includes token creation, signature verification, expiration checks, and token revocation.
"""

import hmac
import hashlib
import json
import base64
import time
import secrets
from typing import Dict, Any, Optional
from shared.configuration.config import get_secret_key

REVOKED_TOKENS = set()


def _base64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _base64url_decode(data: str) -> bytes:
    padding = "=" * (4 - len(data) % 4) if len(data) % 4 != 0 else ""
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def create_token(payload: Dict[str, Any], expires_in_seconds: int = 3600) -> str:
    """
    Creates a signed HMAC-SHA256 JWT token with expiration timestamp and unique token id (jti).
    """
    secret = get_secret_key()
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())

    full_payload = dict(payload)
    full_payload["iat"] = now
    full_payload["exp"] = now + expires_in_seconds
    if "jti" not in full_payload:
        full_payload["jti"] = secrets.token_hex(16)

    header_json = json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_json = json.dumps(full_payload, separators=(",", ":"), sort_keys=True).encode("utf-8")

    header_b64 = _base64url_encode(header_json)
    payload_b64 = _base64url_encode(payload_json)

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    sig_b64 = _base64url_encode(signature)

    return f"{header_b64}.{payload_b64}.{sig_b64}"


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Decodes and cryptographically verifies an HMAC-SHA256 JWT token.
    Returns the payload dictionary if valid, or None if invalid or expired.
    """
    if not token or token in REVOKED_TOKENS:
        return None

    parts = token.strip().split(".")
    if len(parts) != 3:
        return None

    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    secret = get_secret_key()

    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    expected_sig_b64 = _base64url_encode(expected_sig)

    if not hmac.compare_digest(sig_b64, expected_sig_b64):
        return None

    try:
        payload_bytes = _base64url_decode(payload_b64)
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        return None

    # Check expiration
    if "exp" in payload and int(payload["exp"]) < int(time.time()):
        return None

    # Check if jti is revoked
    if payload.get("jti") in REVOKED_TOKENS:
        return None

    return payload


def revoke_token(token_or_jti: str) -> None:
    """Marks a token or JTI as revoked."""
    if "." in token_or_jti:
        decoded = decode_token(token_or_jti)
        if decoded and "jti" in decoded:
            REVOKED_TOKENS.add(decoded["jti"])
    REVOKED_TOKENS.add(token_or_jti)
