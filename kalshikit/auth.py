"""
Kalshi request signing.

Kalshi's v2 API authenticates with RSA-PSS (SHA-256, MGF1-SHA-256, salt length equal to the
digest length), not HMAC. The signed message is "{timestamp_ms}{METHOD}{path}", where path is
the full path from the API root (e.g. "/trade-api/v2/portfolio/balance") without the query
string. See https://docs.kalshi.com/getting_started/quick_start_authenticated_requests.
"""
from __future__ import annotations

import base64
import os
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


class KalshiAuthError(Exception):
    pass


PSS = padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH)


def load_private_key(key_path: str | os.PathLike | None = None) -> rsa.RSAPrivateKey:
    """Load the PEM private key from an explicit path or KALSHI_PRIVATE_KEY_PATH."""
    path = key_path or os.environ.get("KALSHI_PRIVATE_KEY_PATH")
    if not path:
        raise KalshiAuthError("no key path given and KALSHI_PRIVATE_KEY_PATH is not set")
    key_file = Path(path).expanduser()
    if not key_file.exists():
        raise KalshiAuthError(f"private key file not found: {key_file}")
    key = serialization.load_pem_private_key(key_file.read_bytes(), password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise KalshiAuthError(f"key at {key_file} is not an RSA private key")
    return key


def signing_message(timestamp_ms: int, method: str, path: str) -> bytes:
    """The exact bytes Kalshi expects to be signed. Query strings are not part of it."""
    return f"{timestamp_ms}{method.upper()}{path.split('?', 1)[0]}".encode("utf-8")


def sign(private_key: rsa.RSAPrivateKey, timestamp_ms: int, method: str, path: str) -> str:
    """Return the base64 RSA-PSS signature for one request."""
    signature = private_key.sign(signing_message(timestamp_ms, method, path), PSS, hashes.SHA256())
    return base64.b64encode(signature).decode("ascii")


def auth_headers(private_key: rsa.RSAPrivateKey, api_key_id: str, method: str, path: str,
                 *, now_ms: int | None = None) -> dict[str, str]:
    """Build the three KALSHI-ACCESS-* headers for one request."""
    timestamp_ms = int(time.time() * 1000) if now_ms is None else now_ms
    return {
        "KALSHI-ACCESS-KEY": api_key_id,
        "KALSHI-ACCESS-SIGNATURE": sign(private_key, timestamp_ms, method, path),
        "KALSHI-ACCESS-TIMESTAMP": str(timestamp_ms),
    }
