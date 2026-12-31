"""TWSE API client utilities."""

import json
import logging
import threading
import time
from collections.abc import Callable, Sequence
from functools import cached_property
from typing import Any, TypeVar
from urllib.parse import urlsplit

import requests

from .circuit_breaker import CircuitBreaker, failure_of_exception, failure_of_response, is_timeout
from .config import APIConfig
from .deadline import budget_exceeded, held, request_timeout
from .errors import UpstreamFormatError, UpstreamNotJson, page_message
from .http_transport import AttemptTimeout, new_site_session
from .list_rows import CodeIndex, decode_entities
from .response_cache import ExpiringCache
from .types import TWSEDataItem

logger = logging.getLogger(__name__)

# Lock stripes for single-flight: concurrent identical requests wait for the first one
# and read its cached result instead of each hitting upstream.
_FLIGHT_STRIPES = 64

# The column a list publishes a security's code in (no list has two of them).
CODE_FIELDS = ("公司代號", "股票代號", "Code", "權證代號")

T = TypeVar("T")


class _Reply:
    """A response body and what is worked out from it; the cache keeps both together, so they expire together."""

    def __init__(self, body: bytes):
        self.body = body

    def json(self) -> Any:
        text = self.body.decode("utf-8", errors="replace")
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            # Still a JSONDecodeError (callers and tests read e.doc), with a message the tool can show.
            message = "回應不是合法 JSON" if is_not_html(self.body) else page_message(self.body)
            raise UpstreamNotJson(message, e.doc, e.pos) from None

    def rows(self) -> list[TWSEDataItem]:
        rows = self.json()
        if not isinstance(rows, list):
            raise UpstreamFormatError(f"回應不是資料列清單：{str(rows)[:300]}")
        if b"&" in self.body:
            return [decode_entities(row) if isinstance(row, dict) else row for row in rows]
        return rows

    @cached_property
    def by_code(self) -> CodeIndex:
        try:
            return CodeIndex(self.body, CODE_FIELDS)
        except UpstreamFormatError:
            self.json()  # not JSON at all (a maintenance page) is reported as that
            raise


def _always(reply: Any) -> bool:
    return True


def is_zip(body: bytes) -> bool:
    """``cache_if`` for zip downloads: an error page served with HTTP 200 is not kept."""
    return body.startswith(b"PK")


def is_not_html(body: bytes) -> bool:
    """``cache_if`` for CSV downloads: an error page served with HTTP 200 is not kept."""
    return not body.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<")


def throttle_key(url: str) -> str:
    """The site a request counts against for rate limiting: the last three host labels.

    openapi./www./mis./mops./mopsov.twse.com.tw all map to ``twse.com.tw``, as do
    www.taifex.com.tw and openapi.taifex.com.tw to ``taifex.com.tw``. Subdomains of one
    exchange may sit behind the same IP-blocking firewall, so they share one interval
    rather than each getting its own and multiplying the rate seen from our IP.
    """
    host = (urlsplit(url).hostname or "").lower()
    return ".".join(host.split(".")[-3:])


class TWSEAPIClient:
    """Client for Taiwan Stock Exchange API."""


    def __init__(self,
                 base_url: str = APIConfig.BASE_URL,
                 user_agent: str = APIConfig.USER_AGENT,
                 request_interval: float = APIConfig.REQUEST_INTERVAL,
                 verify_ssl: bool = APIConfig.VERIFY_SSL,
                 cache_ttl: float = APIConfig.CACHE_TTL,
                 breaker: CircuitBreaker | None = None):
        """Initialize the API client."""
        self.base_url = base_url
        self.user_agent = user_agent
        self.request_interval = request_interval
        self.verify_ssl = verify_ssl
        self.cache_ttl = cache_ttl
        # Stops requests to a site that keeps failing or refuses us (utils/circuit_breaker.py).
        self.breaker = breaker if breaker is not None else CircuitBreaker(
            APIConfig.BREAKER_FAILURES, APIConfig.BREAKER_COOLDOWN, APIConfig.BREAKER_MAX_COOLDOWN)
        # Tools run in worker threads (see handle_api_errors), so every piece of shared
        # state below is guarded. One throttle clock and lock per site (throttle_key):
        # requests to one site stay one at a time and spaced, other sites proceed meanwhile.
        self._site_locks: dict[str, threading.Lock] = {}
        self._site_locks_guard = threading.Lock()
        self._last_request_at: dict[str, float] = {}
        # One pooled session per site (utils/http_transport.py), used only under that site's lock.
        self._sessions: dict[str, requests.Session] = {}
        self._flight_locks = [threading.Lock() for _ in range(_FLIGHT_STRIPES)]
        # Raw response bodies: every OpenAPI list, and the fetch_json / fetch_bytes calls that opt in with
        # cache_ttl. Bytes, not parsed objects, so no caller can mutate what another caller receives, and so
        # their size is known (the list of every warrant is 48 MB, 84 MB once parsed). A list looked up by code
        # also keeps where each code's rows are (utils/list_rows.py), not counted here: 13 MB for the warrants.
        self._response_cache: ExpiringCache[_Reply] = ExpiringCache(
            APIConfig.RESPONSE_CACHE_MAX_ENTRIES, APIConfig.RESPONSE_CACHE_MAX_BYTES,
            size_of=lambda reply: len(reply.body))

    def _site_lock(self, site: str) -> threading.Lock:
        with self._site_locks_guard:
            return self._site_locks.setdefault(site, threading.Lock())

    def _flight_lock(self, key: str) -> threading.Lock:
        return self._flight_locks[hash(key) % _FLIGHT_STRIPES]

    def _throttle(self, site: str) -> None:
        """Wait until ``request_interval`` has passed since the last request to ``site``.

        Called with the site's lock held. Sleeping here blocks only this worker thread.
        Monotonic clock: a wall-clock adjustment must not stretch or skip the wait.
        """
        last = self._last_request_at.get(site)
        if last is None:
            return
        wait = self.request_interval - (time.monotonic() - last)
        if wait > 0:
            logger.debug(f"Rate limiting {site}: sleeping for {wait:.2f} seconds")
            time.sleep(wait)

    def new_session(self, url: str) -> requests.Session:
        """A session of the caller's own for ``url``'s site, with the TLS policy and retries every request has
        (utils/http_transport.py). The caller closes it."""
        return new_site_session(throttle_key(url), verify=self.verify_ssl)

    def _request(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = APIConfig.DEFAULT_TIMEOUT,
        method: str = "GET",
        data: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        session: requests.Session | None = None,
        expect_json: bool = False,
    ) -> requests.Response:
        """Throttle, send GET/POST, stamp last-request time, and return the response.

        Sent through the site's pooled session (TLS policy and retries: utils/http_transport.py).
        Pass ``session`` (a ``new_session``) for flows that need cookies carried between requests: the TDCC
        query page ties a one-time form token to a JSESSIONID cookie.
        The outcome goes to the site's circuit breaker; while it is open this raises
        ``UpstreamUnavailable`` without sending. ``expect_json`` lets an empty body or an HTML page
        count as a failure (see utils/circuit_breaker.py). Inside a ``utils.deadline.time_budget``
        the timeout is cut to what is left, and a spent budget raises ``DeadlineExceeded``.
        """
        site = throttle_key(url)
        self.breaker.check(site)  # fail fast rather than queue behind the site lock
        # Held through the request, not just the wait: two threads that both waited out
        # the interval would otherwise send back-to-back. Retries happen inside it too.
        with held(self._site_lock(site)):
            self.breaker.check(site)  # the circuit may have opened while this thread waited
            self._throttle(site)
            # Inside a time_budget: no request once it is spent, and none waits past it.
            timeout, cut_by_budget = request_timeout(timeout)
            # requests hands a urllib3 Timeout to the pool as is; its type stubs do not list it.
            attempt_timeout: Any = AttemptTimeout(timeout)
            logger.info(f"Fetching {method} {url} params={params}")
            own = session is None
            if own:
                session = self._sessions.get(site) or self._sessions.setdefault(site, self.new_session(url))
            try:
                resp = session.request(
                    method,
                    url,
                    params=params,
                    data=data,
                    json=json_body,
                    headers=headers or {"User-Agent": self.user_agent, "Accept": "application/json"},
                    verify=self.verify_ssl,
                    timeout=attempt_timeout,
                )
            except requests.RequestException as e:
                if cut_by_budget and is_timeout(e):
                    # Our budget ran out, not the site's patience: not a failure of the site.
                    raise budget_exceeded() from e
                failure = failure_of_exception(e)
                if failure is not None:
                    self.breaker.failure(site, failure)
                raise
            finally:
                # Stamp even when the call raises (timeout, connection error) or the
                # response turns out to be an error status. A failed request still cost the
                # upstream a hit, so leaving the stamp stale would make _throttle() see a
                # huge elapsed time and skip the interval entirely — the loops that sit on top
                # of this (e.g. MI_MARGN's walk-back to the latest trading day) would then fire
                # back-to-back with no spacing, exactly when TWSE is rate-limiting or down.
                self._last_request_at[site] = time.monotonic()
                if own:
                    session.cookies.clear()  # keep calls stateless; only the pooled connections persist
            # Recorded before the lock is released, so a request queued behind this one sees it.
            failure = failure_of_response(resp.status_code, resp.content, expect_json, getattr(resp, "headers", None))
            if failure is None:
                self.breaker.success(site)
            else:
                self.breaker.failure(site, failure)
        resp.raise_for_status()
        return resp

    def _fetch(self, url: str, read: Callable[[_Reply], T], cache_ttl: float = 0,
               cache_if: Callable[[T], bool] = _always, **request: Any) -> T:
        """``read(reply)`` for this exact request (``request``: ``_request``'s arguments), the reply served from
        memory for ``cache_ttl`` seconds. An exception names the URL in a note.

        Only a usable reply is stored: ``_request`` raises on HTTP errors, ``read`` on a body that is not what was
        asked for (not JSON), and an empty body, a block page or a reply (as read) ``cache_if`` turns down is handed
        back without being kept — otherwise a maintenance page would be served for the whole TTL after the site recovered.
        Caching is off when the client's global ``cache_ttl`` is 0 (``TWSE_CACHE_TTL=0``), and for a request with a
        session of its own.
        """
        try:
            if cache_ttl <= 0 or self.cache_ttl <= 0 or request.get("session") is not None:
                return read(_Reply(self._request(url, **request).content))
            key = json.dumps([request.get("method"), url, request.get("params"), request.get("data"),
                              request.get("json_body")], sort_keys=True, ensure_ascii=False, default=str)
            with held(self._flight_lock(key)):
                reply = self._response_cache.get(key, cache_ttl)
                if reply is None:
                    reply = _Reply(self._request(url, **request).content)
                    result = read(reply)
                    refused = failure_of_response(200, reply.body, expect_json=False) is not None
                    if reply.body.strip() and not refused and cache_if(result):
                        self._response_cache.put(key, reply, cache_ttl)
                    return result
            return read(reply)
        except Exception as e:
            e.add_note(f"while fetching {url}")
            raise

    def _fetch_list(self, endpoint: str, read: Callable[[_Reply], T], timeout: float) -> T:
        """``read`` of a TWSE OpenAPI list endpoint, cached for ``self.cache_ttl`` seconds."""
        return self._fetch(f"{self.base_url}{endpoint}", read, self.cache_ttl, method="GET", timeout=timeout,
                           expect_json=True)

    def fetch_data(self, endpoint: str, timeout: float = APIConfig.DEFAULT_TIMEOUT) -> list[TWSEDataItem]:
        """The rows of a TWSE OpenAPI list endpoint (base_url-relative).

        Replies are cached in-memory per endpoint for ``self.cache_ttl`` seconds. OpenAPI
        list endpoints (company profiles, financials, governance, etc.) change at most daily,
        but a single prompt often triggers several tools that read the same full list within
        seconds of each other — the cache turns those into one HTTP round-trip.

        A body that is not JSON raises: TWSE serves an HTML maintenance page on some outages, and
        returning [] would render that as "this endpoint has no data" — a false negative
        indistinguishable from a genuinely empty result. JSON that is not a list (an error object, say)
        raises ``UpstreamFormatError`` for the same reason, rather than passing for one row.
        """
        return self._fetch_list(endpoint, _Reply.rows, timeout)

    def fetch_company_data(self, endpoint: str, code: str, timeout: float = APIConfig.DEFAULT_TIMEOUT) -> list[TWSEDataItem]:
        """Every row a list endpoint has for ``code``, in its order; empty if it has none.

        Some lists have several rows per company (a row per regulation, per major shareholder, per filing),
        so callers show them all rather than the first.

        Failures propagate deliberately. An empty list means "this endpoint has no row
        for ``code``" and nothing else: a list without a code column raises
        ``UpstreamFormatError``, and swallowing timeouts, 5xx or maintenance
        pages here would collapse "the API is down" into that same reply and
        make every caller report a confident false negative. Callers are tools
        wrapped in ``@handle_api_errors``, which turns the exception into
        ``MSG_QUERY_FAILED``.
        """
        return self._fetch_list(endpoint, lambda reply: reply.by_code.rows(code), timeout)

    def fetch_rows(self, endpoint: str, timeout: float = APIConfig.DEFAULT_TIMEOUT) -> Sequence[TWSEDataItem]:
        """The rows of ``fetch_data``, each parsed only when it is read: for a page of a list with tens of thousands of rows
        (every warrant). The list must publish a code column, like those of ``fetch_company_data``."""
        return self._fetch_list(endpoint, lambda reply: reply.by_code.all, timeout)

    def fetch_latest_market_data(self, endpoint: str, count: int | None = None, timeout: float = APIConfig.DEFAULT_TIMEOUT) -> list[TWSEDataItem]:
        """Fetch the trailing ``count`` records of a list endpoint.

        As with ``fetch_company_data``, failures propagate rather than degrading
        to an empty list — an empty list is a factual claim about the market data.
        """
        data = self.fetch_data(endpoint, timeout)
        return data[-count:] if data and count is not None else data

    def fetch_json(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        timeout: float = APIConfig.DEFAULT_TIMEOUT,
        headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        cache_ttl: float = 0,
        data: dict[str, Any] | None = None,
        cache_if: Callable[[Any], bool] = _always,
    ) -> Any:
        """Fetch raw JSON from an arbitrary full URL (not base_url-relative).

        Used for legacy TWSE endpoints and external APIs (mis.twse.com.tw,
        tpex.org.tw, taifex.com.tw) where callers supply the complete URL.
        Passing ``json_body`` sends a POST with that JSON payload instead of a GET
        (mops.twse.com.tw's ``/mops/api/*`` endpoints only accept JSON POSTs); ``data`` sends
        a form POST. A body that is not JSON raises ``json.JSONDecodeError``.
        ``cache_ttl`` > 0 serves an identical request from memory for that many seconds; ``cache_if`` says
        whether the parsed reply is worth keeping (an error the source reports with HTTP 200 is not).
        """
        return self._fetch(url, _Reply.json, cache_ttl, cache_if, params=params, headers=headers, timeout=timeout,
                           method="GET" if json_body is None and data is None else "POST",
                           data=data, json_body=json_body, expect_json=True)

    def fetch_bytes(
        self,
        url: str,
        data: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = APIConfig.DEFAULT_TIMEOUT,
        method: str = "GET",
        cache_ttl: float = 0,
        session: requests.Session | None = None,
        cache_if: Callable[[bytes], bool] = _always,
    ) -> bytes:
        """Fetch raw response bytes from an arbitrary full URL, supporting POST form submissions.

        Used for HTML-form download endpoints that return non-JSON bodies (e.g. Big5-encoded
        CSV from www.taifex.com.tw's data-download pages), which callers decode themselves.
        ``cache_ttl`` > 0 serves an identical request from memory for that many seconds; ``cache_if``
        says whether a body is worth keeping (``is_zip``, ``is_not_html``, or the source's own check).
        A ``session`` makes the call stateful (cookies persist), so it is never cached.
        """
        return self._fetch(url, lambda reply: reply.body, cache_ttl, cache_if, params=params, data=data,
                           headers=headers, timeout=timeout, method=method, session=session)
