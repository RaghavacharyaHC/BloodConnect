"""
BloodConnect Resilient Inter-Service HTTP Client
Used for synchronous REST communication between microservices.
Provides timeouts, retries for idempotent calls, error handling, and internal authentication.
"""

import time
import requests
from typing import Dict, Any, Optional
from shared.configuration.config import INTERNAL_SERVICE_KEY


class ServiceClient:
    """HTTP Client for resilient cross-service communication."""
    def __init__(self, base_url: str, default_timeout: float = 5.0, max_retries: int = 2):
        self.base_url = base_url.rstrip("/")
        self.timeout = default_timeout
        self.max_retries = max_retries

    def _get_headers(self, token: Optional[str] = None, custom_headers: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "X-Service-Auth": INTERNAL_SERVICE_KEY,
        }
        if token:
            headers["Authorization"] = f"Bearer {token}" if not token.startswith("Bearer ") else token
        if custom_headers:
            headers.update(custom_headers)
        return headers

    def get(self, endpoint: str, params: Optional[Dict[str, Any]] = None, token: Optional[str] = None) -> requests.Response:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = self._get_headers(token)

        last_exc = None
        for attempt in range(self.max_retries + 1):
            try:
                return requests.get(url, params=params, headers=headers, timeout=self.timeout)
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.15 * (attempt + 1))
        raise RuntimeError(f"Failed to reach service at {url} after {self.max_retries + 1} attempts: {last_exc}")

    def post(self, endpoint: str, json_data: Optional[Dict[str, Any]] = None, token: Optional[str] = None, idempotency_key: Optional[str] = None) -> requests.Response:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        custom_headers = {}
        if idempotency_key:
            custom_headers["X-Idempotency-Key"] = idempotency_key
        headers = self._get_headers(token, custom_headers)

        try:
            return requests.post(url, json=json_data or {}, headers=headers, timeout=self.timeout)
        except requests.RequestException as exc:
            raise RuntimeError(f"Service POST request to {url} failed: {exc}")

    def put(self, endpoint: str, json_data: Optional[Dict[str, Any]] = None, token: Optional[str] = None) -> requests.Response:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = self._get_headers(token)
        try:
            return requests.put(url, json=json_data or {}, headers=headers, timeout=self.timeout)
        except requests.RequestException as exc:
            raise RuntimeError(f"Service PUT request to {url} failed: {exc}")

    def delete(self, endpoint: str, token: Optional[str] = None) -> requests.Response:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = self._get_headers(token)
        try:
            return requests.delete(url, headers=headers, timeout=self.timeout)
        except requests.RequestException as exc:
            raise RuntimeError(f"Service DELETE request to {url} failed: {exc}")
