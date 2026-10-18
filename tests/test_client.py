import json
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from kalshikit import KalshiApiError, KalshiClient, PageStats


class FakeTransport:
    """Replays scripted (status, headers, body) responses and records each request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": body})
        status, hdrs, payload = self.responses.pop(0)
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return status, hdrs, raw

    def params(self, i):
        return {k: v[0] for k, v in parse_qs(urlparse(self.calls[i]["url"]).query).items()}


def make_client(responses, **kw):
    sleeps = []
    t = FakeTransport(responses)
    c = KalshiClient(transport=t, sleep=sleeps.append, min_interval=0, **kw)
    return c, t, sleeps


def test_paginates_until_cursor_runs_out():
    c, t, _ = make_client([
        (200, {}, {"markets": [{"ticker": "A"}, {"ticker": "B"}], "cursor": "c1"}),
        (200, {}, {"markets": [{"ticker": "C"}], "cursor": "c2"}),
        (200, {}, {"markets": [{"ticker": "D"}], "cursor": ""}),
    ])
    stats = PageStats()
    tickers = [m["ticker"] for m in c.paginate("/markets", "markets", stats=stats)]
    assert tickers == ["A", "B", "C", "D"]
    assert (stats.pages, stats.items, stats.truncated) == (3, 4, False)
    assert "cursor" not in t.params(0)
    assert t.params(1)["cursor"] == "c1" and t.params(2)["cursor"] == "c2"


def test_page_cap_is_reported_as_truncated():
    c, _, _ = make_client([(200, {}, {"markets": [{"ticker": str(i)}], "cursor": f"c{i}"})
                           for i in range(5)])
    stats = PageStats()
    items = list(c.paginate("/markets", "markets", max_pages=3, stats=stats))
    assert len(items) == 3 and stats.truncated and stats.last_cursor == "c2"


def test_empty_page_with_cursor_stops():
    c, _, _ = make_client([(200, {}, {"markets": [], "cursor": "dangling"})])
    assert list(c.paginate("/markets", "markets")) == []


def test_retries_429_honoring_retry_after():
    c, t, sleeps = make_client([
        (429, {"Retry-After": "3"}, b"slow down"),
        (503, {}, b"unavailable"),
        (200, {}, {"ok": True}),
    ])
    assert c.request("GET", "/exchange/status") == {"ok": True}
    assert sleeps == [3.0, 4]  # Retry-After first, then exponential (attempt 1 -> 2**2)
    assert len(t.calls) == 3


def test_backoff_is_capped():
    c, _, sleeps = make_client([(429, {"Retry-After": "600"}, b""), (200, {}, {})], max_backoff=60)
    c.request("GET", "/x")
    assert sleeps == [60]


def test_client_errors_are_not_retried():
    c, t, sleeps = make_client([(404, {}, b'{"error":"not_found"}')])
    with pytest.raises(KalshiApiError) as e:
        c.get_market("NOPE")
    assert e.value.status == 404 and len(t.calls) == 1 and sleeps == []


def test_gives_up_after_retries():
    c, t, _ = make_client([(500, {}, b"boom")] * 3, retries=2)
    with pytest.raises(KalshiApiError):
        c.request("GET", "/x")
    assert len(t.calls) == 3


def test_market_window_filters():
    c, t, _ = make_client([(200, {}, {"markets": [], "cursor": ""})])
    now = datetime(2026, 10, 1, tzinfo=timezone.utc)
    list(c.iter_markets(close_within_days=10, now=now))
    p = t.params(0)
    assert p["status"] == "open" and p["mve_filter"] == "exclude" and p["limit"] == "1000"
    assert int(p["max_close_ts"]) - int(p["min_close_ts"]) == 10 * 86400


def test_none_params_are_dropped():
    c, t, _ = make_client([(200, {}, {"orderbook": {}})])
    c.get_orderbook("T")
    assert "depth" not in t.params(0)


def test_signed_request_signs_full_path(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = tmp_path / "k.pem"
    pem.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                      serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    c, t, _ = make_client([(200, {}, {"balance": 1234})], api_key_id="kid",
                          private_key_path=str(pem))
    assert c.get_balance() == {"balance": 1234}
    h = t.calls[0]["headers"]
    assert h["KALSHI-ACCESS-KEY"] == "kid" and "KALSHI-ACCESS-SIGNATURE" in h


def test_public_requests_carry_no_auth_headers():
    c, t, _ = make_client([(200, {}, {"market": {"ticker": "T"}})])
    assert c.get_market("T") == {"ticker": "T"}
    assert not any(k.startswith("KALSHI-") for k in t.calls[0]["headers"])
