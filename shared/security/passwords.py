"""
BloodConnect Password Hashing & Verification
Employs standard PBKDF2:SHA256 hashing via Werkzeug security.
"""

from typing import Optional
from werkzeug.security import generate_password_hash, check_password_hash


def hash_password(password: str) -> str:
    """Hashes a plaintext password securely."""
    if not password:
        raise ValueError("Password cannot be empty.")
    return generate_password_hash(password)


def verify_password(password_hash: Optional[str], password: str) -> bool:
    """Verifies a plaintext password against the stored hash."""
    if not password_hash or not password:
        return False
    return check_password_hash(password_hash, password)
