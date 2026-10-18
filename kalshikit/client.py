"""
Read-only Kalshi v2 REST client: retries, rate limiting, cursor pagination, optional signing.

Public market data needs no credentials. Portfolio reads (balance, positions) are signed when
an API key id and private key are configured. This client deliberately has no order methods.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterator
from urllib.parse import urlencode, urlparse

from . import auth
from .ratelimit import RateLimiter

DEFAULT_BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}

# (method, url, headers, body, timeout) -> (status, response headers, response body)
Transport = Callable[[str, str, dict, bytes | None, float], tuple[int, dict, bytes]]


class KalshiApiError(Exception):
    def __init__(self, status: int, body: str, url: str = ""):
        super().__init__(f"Kalshi API error {status} for {url}: {body[:300]}")
        self.status = status
        self.body = body
        self.url = url


def urllib_transport(method: str, url: str, headers: dict, body: bytes | None,
                     timeout: float) -> tuple[int, dict, bytes]:
    """Default transport. HTTP errors come back as a status code, not an exception."""
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


@dataclass
class PageStats:
    """What a paginated fetch actually covered, so callers can report completeness honestly."""
    pages: int = 0
    items: int = 0
    truncated: bool = False  # stopped at max_pages with a cursor still pending
    last_cursor: str = ""


@dataclass
class KalshiClient:
    base_url: str = DEFAULT_BASE_URL
    api_key_id: str | None = None
    private_key_path: str | None = None
    min_interval: float = 0.15          # seconds between requests
    retries: int = 4
    max_backoff: float = 60.0
    timeout: float = 30.0
    transport: Transport = urllib_transport
    sleep: Callable[[float], None] = time.sleep
    _limiter: RateLimiter = field(init=False, repr=False)
    _key: Any = field(init=False, default=None, repr=False)

    def __post_init__(self):
        self.base_url = self.base_url.rstrip("/")
        self.api_key_id = self.api_key_id or os.environ.get("KALSHI_API_KEY_ID")
        self._limiter = RateLimiter(self.min_interval, sleep=self.sleep)

    # ── transport ───────────────────────────────────────────────────────────

    def _signing_key(self):
        if self._key is None:
            self._key = auth.load_private_key(self.private_key_path)
        return self._key

    def request(self, method: str, path: str, params: dict | None = None, *,
                signed: bool = False, body: dict | None = None) -> dict:
        """One API call with rate limiting and retry on 429/5xx/network errors.

        Honors Retry-After when present, otherwise backs off exponentially (2, 4, 8, ... s,
        capped at max_backoff). Non-retryable errors raise KalshiApiError immediately.
        """
        query = f"?{urlencode({k: v for k, v in (params or {}).items() if v is not None})}" if params else ""
        url = f"{self.base_url}{path}{query}"
        data = json.dumps(body).encode("utf-8") if body is not None else None

        for attempt in range(self.retries + 1):
            headers = {"Accept": "application/json"}
            if data is not None:
                headers["Content-Type"] = "application/json"
            if signed:
                if not self.api_key_id:
                    raise auth.KalshiAuthError("signed request needs KALSHI_API_KEY_ID")
                full_path = urlparse(self.base_url).path + path
                headers.update(auth.auth_headers(self._signing_key(), self.api_key_id, method, full_path))

            self._limiter.wait()
            try:
                status, resp_headers, raw = self.transport(method, url, headers, data, self.timeout)
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt == self.retries:
                    raise
                self.sleep(min(2 ** (attempt + 1), self.max_backoff))
                continue

            if 200 <= status < 300:
                return json.loads(raw) if raw else {}
            text = raw.decode("utf-8", errors="replace")
            if status not in RETRYABLE_STATUS or attempt == self.retries:
                raise KalshiApiError(status, text, url)
            self.sleep(min(_retry_after(resp_headers) or 2 ** (attempt + 1), self.max_backoff))
        raise AssertionError("unreachable")

    def paginate(self, path: str, item_key: str, params: dict | None = None, *,
                 page_size: int = 1000, max_pages: int = 500,
                 stats: PageStats | None = None) -> Iterator[dict]:
        """Yield every item across cursor pages.

        Stops when the cursor runs out or a page is empty. Hitting `max_pages` with a cursor
        still pending sets `stats.truncated` rather than silently returning a partial list.
        """
        stats = stats if stats is not None else PageStats()
        cursor = ""
        while True:
            page_params = {**(params or {}), "limit": page_size}
            if cursor:
                page_params["cursor"] = cursor
            data = self.request("GET", path, page_params)
            batch = data.get(item_key) or []
            stats.pages += 1
            stats.items += len(batch)
            yield from batch
            cursor = data.get("cursor") or ""
            stats.last_cursor = cursor
            if not cursor or not batch:
                return
            if stats.pages >= max_pages:
                stats.truncated = True
                return

    # ── public market data ──────────────────────────────────────────────────

    def iter_markets(self, *, status: str = "open", close_within_days: int | None = None,
                     exclude_combos: bool = True, stats: PageStats | None = None,
                     max_pages: int = 500, now: datetime | None = None, **filters) -> Iterator[dict]:
        """Open markets, optionally only those closing within N days.

        exclude_combos drops multivariate (parlay-style) markets server-side, which shrinks
        the result set several-fold when callers don't want them anyway.
        """
        params: dict[str, Any] = {"status": status, **filters}
        if close_within_days is not None:
            now = now or datetime.now(timezone.utc)
            params["min_close_ts"] = int(now.timestamp())
            params["max_close_ts"] = int((now + timedelta(days=close_within_days)).timestamp())
        if exclude_combos:
            params["mve_filter"] = "exclude"
        return self.paginate("/markets", "markets", params, stats=stats, max_pages=max_pages)

    def get_market(self, ticker: str) -> dict:
        return self.request("GET", f"/markets/{ticker}").get("market", {})

    def iter_series(self, stats: PageStats | None = None) -> Iterator[dict]:
        return self.paginate("/series", "series", page_size=200, stats=stats)

    def get_orderbook(self, ticker: str, depth: int | None = None) -> dict:
        return self.request("GET", f"/markets/{ticker}/orderbook", {"depth": depth})

    # ── signed, read-only portfolio data ────────────────────────────────────

    def get_balance(self) -> dict:
        return self.request("GET", "/portfolio/balance", signed=True)

    def iter_positions(self, stats: PageStats | None = None) -> Iterator[dict]:
        cursor = ""
        stats = stats if stats is not None else PageStats()
        while True:
            data = self.request("GET", "/portfolio/positions",
                                {"limit": 200, "cursor": cursor or None}, signed=True)
            batch = data.get("market_positions") or []
            stats.pages += 1
            stats.items += len(batch)
            yield from batch
            cursor = data.get("cursor") or ""
            if not cursor or not batch:
                return


def _retry_after(headers: dict) -> float | None:
    for k, v in (headers or {}).items():
        if k.lower() == "retry-after":
            try:
                return max(float(v), 0.0)
            except (TypeError, ValueError):
                return None  # HTTP-date form: fall back to exponential backoff
    return None
