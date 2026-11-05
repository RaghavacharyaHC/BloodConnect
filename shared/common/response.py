"""
BloodConnect Standard API Response Helper
Provides uniform JSON response format across all microservices.
"""

from typing import Any, Optional
from flask import jsonify, Response


def json_success(data: Any = None, message: str = "Success", status_code: int = 200) -> Response:
    """Returns a standardized successful JSON response."""
    payload = {
        "status": "success",
        "message": message,
        "data": data if data is not None else {},
    }
    return jsonify(payload), status_code


def json_error(message: str, status_code: int = 400, details: Optional[Any] = None) -> Response:
    """Returns a standardized error JSON response."""
    payload = {
        "status": "error",
        "message": message,
    }
    if details is not None:
        payload["details"] = details
    return jsonify(payload), status_code
