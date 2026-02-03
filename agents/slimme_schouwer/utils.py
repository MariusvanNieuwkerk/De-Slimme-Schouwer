from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple


def canonicalize_text(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def sha256_hex_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_hex_text(text: str) -> str:
    return sha256_hex_bytes(canonicalize_text(text).encode("utf-8"))


def parse_v1_signature(header_value: str) -> Optional[str]:
    """
    Expected: "v1=<hex>" (may include additional segments).
    """
    if not header_value:
        return None
    parts = [p.strip() for p in header_value.replace(",", ";").split(";") if p.strip()]
    for p in parts:
        if p.startswith("v1="):
            return p.split("=", 1)[1].strip()
    return None


def get_signing_secret() -> str:
    """
    Supports:
      - TASKYARD_SECRET (single secret)
      - TASKYARD_SECRETS (JSON map for rotation) + TASKYARD_SIGNING_KID
    """
    secrets_json = os.getenv("TASKYARD_SECRETS")
    if secrets_json:
        secrets = json.loads(secrets_json)
        if isinstance(secrets, dict) and secrets:
            kid = os.getenv("TASKYARD_SIGNING_KID")
            if kid and kid in secrets:
                return str(secrets[kid])
            # Fallback: first secret in map
            first_key = next(iter(secrets.keys()))
            return str(secrets[first_key])

    secret = os.getenv("TASKYARD_SECRET")
    if not secret:
        raise RuntimeError("TASKYARD_SECRET ontbreekt")
    return secret


def verify_timestamp(ts_header: str, *, max_skew_seconds: int = 300) -> int:
    try:
        ts = int(ts_header)
    except Exception:
        raise ValueError("Ongeldige X-Taskyard-Timestamp")

    now = int(time.time())
    if abs(now - ts) > max_skew_seconds:
        raise ValueError("Timestamp buiten toegestane skew")
    return ts


def expected_signature_hex(*, secret: str, ts: int, job_id: str, payload_sha256: str) -> str:
    msg = f"{ts}.POST./run.{job_id}.{payload_sha256}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_taskyard_signature(
    *,
    secret: str,
    ts: int,
    job_id: str,
    payload_sha256: str,
    signature_header: str,
) -> None:
    provided = parse_v1_signature(signature_header or "")
    if not provided:
        raise ValueError("Ontbrekende/ongeldige X-Taskyard-Signature")

    expected = expected_signature_hex(secret=secret, ts=ts, job_id=job_id, payload_sha256=payload_sha256)
    if not hmac.compare_digest(provided, expected):
        raise ValueError("Signature mismatch")


def b64encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


@dataclass
class IdempotencyEntry:
    expires_at: float
    response_json: Dict[str, Any]


class InMemoryIdempotencyStore:
    def __init__(self, ttl_seconds: int = 3600):
        self.ttl_seconds = ttl_seconds
        self._store: Dict[str, IdempotencyEntry] = {}

    def _gc(self) -> None:
        now = time.time()
        for k in list(self._store.keys()):
            if self._store[k].expires_at <= now:
                del self._store[k]

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        self._gc()
        entry = self._store.get(key)
        if not entry:
            return None
        return entry.response_json

    def set(self, key: str, response_json: Dict[str, Any]) -> None:
        self._gc()
        self._store[key] = IdempotencyEntry(expires_at=time.time() + self.ttl_seconds, response_json=response_json)
