import base64

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from kalshikit import auth


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def test_signature_verifies_with_pss(key):
    sig = auth.sign(key, 1700000000000, "GET", "/trade-api/v2/portfolio/balance")
    key.public_key().verify(
        base64.b64decode(sig),
        b"1700000000000GET/trade-api/v2/portfolio/balance",
        auth.PSS,
        hashes.SHA256(),
    )


def test_query_string_is_not_signed(key):
    assert auth.signing_message(1, "get", "/trade-api/v2/portfolio/orders?status=resting") == \
        b"1GET/trade-api/v2/portfolio/orders"


def test_pss_is_randomized_but_both_verify(key):
    a = auth.sign(key, 5, "GET", "/p")
    b = auth.sign(key, 5, "GET", "/p")
    assert a != b  # PSS salt
    for s in (a, b):
        key.public_key().verify(base64.b64decode(s), b"5GET/p", auth.PSS, hashes.SHA256())


def test_headers(key):
    h = auth.auth_headers(key, "key-id", "GET", "/trade-api/v2/portfolio/balance", now_ms=42)
    assert h["KALSHI-ACCESS-KEY"] == "key-id"
    assert h["KALSHI-ACCESS-TIMESTAMP"] == "42"
    assert base64.b64decode(h["KALSHI-ACCESS-SIGNATURE"])


def test_load_private_key_roundtrip(tmp_path, key):
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    p = tmp_path / "k.pem"
    p.write_bytes(pem)
    loaded = auth.load_private_key(p)
    assert loaded.private_numbers() == key.private_numbers()


def test_load_private_key_errors(tmp_path, monkeypatch):
    monkeypatch.delenv("KALSHI_PRIVATE_KEY_PATH", raising=False)
    with pytest.raises(auth.KalshiAuthError):
        auth.load_private_key()
    with pytest.raises(auth.KalshiAuthError):
        auth.load_private_key(tmp_path / "missing.pem")
