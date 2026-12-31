"""Shared test helpers for the live contract tests (tests/contract/) and offline unit tests."""

import http.server
import json
import threading
import time
from contextlib import contextmanager
from functools import cache

import pytest
import requests

from utils.api_client import TWSEAPIClient

TAIFEX_OPENAPI_HOST = "openapi.taifex.com.tw"


@contextmanager
def scripted_server(*replies):
    """127.0.0.1 上的 HTTP 伺服器：依序回覆 ``replies``（(status, headers, body) 或
    (status, headers, body, 延遲秒數)），之後一律 200 JSON。

    yield (url, seen)，seen 記錄每個請求的 method、client port、Cookie 與時間。傳輸層的行為（urllib3 的
    retry、連線重用、circuit breaker 看到的真實 response）用假 response 測不到，所以用它。
    """
    seen = []
    queue = list(replies)

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # keep-alive，連線才能重用

        def _reply(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            seen.append({"method": self.command, "port": self.client_address[1],
                         "cookie": self.headers.get("Cookie"), "at": time.monotonic()})
            status, headers, body, *delay = queue.pop(0) if queue else (200, {}, b'{"ok": true}')
            if delay:
                time.sleep(delay[0])
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            if "Content-Length" not in headers:  # 測試可以宣告比 body 長的長度，模擬傳到一半停住
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = _reply

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/data", seen
    finally:
        server.shutdown()
        server.server_close()


def _is_csv(body: str) -> bool:
    """True when a body is an endpoint's CSV form instead of JSON (or an HTML page).

    openapi.taifex.com.tw intermittently answers with the CSV rendering of the same dataset even
    when the request sends ``Accept: application/json``. Measured 2026-08-28: va01 and
    PutCallRatio served CSV for a stretch of minutes and JSON afterwards, while
    MarketDataOfMajorInstitutionalTradersDividedByFuturesAndOptionsBytheDate served CSV
    on 30 consecutive requests over 30s and its siblings served JSON throughout. The
    blocks are per-endpoint and last minutes, so ``--reruns 2 --reruns-delay 5`` does not
    clear them.

    It is the same data in another encoding, not a renamed or dropped field, so for that host it is
    transient noise rather than the contract break these tests exist to catch.
    """
    stripped = body.lstrip("\ufeff").lstrip()
    return bool(stripped) and stripped[0] not in "{[<" and "," in stripped.splitlines()[0]


@contextmanager
def _skip_if_transient(source: str, taifex_openapi: bool = False):
    """Skip the test on the upstream's transient failures: 5xx, no connection, a stream cut off mid-transfer, an empty
    body where JSON was expected, or openapi.taifex.com.tw's CSV form. Everything else propagates — a 4xx, a body in
    another format, ``UpstreamFormatError`` — because that is what these tests exist to catch.
    """
    try:
        yield
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code >= 500:
            pytest.skip(f"Upstream server error ({e.response.status_code}): {source}")
        raise
    except requests.ConnectionError as e:
        pytest.skip(f"Cannot reach upstream: {source} — {e}")
    except requests.exceptions.ChunkedEncodingError as e:
        pytest.skip(f"Upstream connection dropped mid-response: {source} — {e}")
    except json.JSONDecodeError as e:
        # Only a genuinely empty body is a hiccup. A body that fails to parse (e.g. the endpoint started returning
        # CSV/HTML instead of JSON — see issue #58 for a real occurrence) is a permanent format change.
        doc = getattr(e, "doc", None) or ""
        if not doc.strip():
            pytest.skip(f"Upstream returned an empty body: {source} — {e}")
        if taifex_openapi and _is_csv(doc):
            # A site-wide, permanent switch to CSV would still fail: see
            # test_taifex_api.py::test_openapi_still_serves_json_for_some_endpoint.
            pytest.skip(f"{TAIFEX_OPENAPI_HOST} served CSV instead of JSON (transient): {source}")
        raise


@cache
def live_client() -> TWSEAPIClient:
    """The client every live test shares, so its request interval holds across them."""
    return TWSEAPIClient()


def fetch_or_skip(url: str, **kwargs):
    """The JSON at ``url``; skips on a transient upstream failure."""
    with _skip_if_transient(url, taifex_openapi=TAIFEX_OPENAPI_HOST in url):
        return live_client().fetch_json(url, **kwargs)


def gateway_or_skip(gateway, *args, **kwargs):
    """Call a sources/ gateway with the shared live client; skips on a transient upstream failure. A format change
    (``UpstreamFormatError``) fails the test."""
    with _skip_if_transient(gateway.__name__, taifex_openapi=gateway.__module__ == "sources.taifex.openapi"):
        return gateway(live_client(), *args, **kwargs)


def fetch_bytes_or_skip(url: str, **kwargs) -> bytes:
    """``fetch_or_skip`` for CSV / zip / HTML sources; an empty body is transient too."""
    with _skip_if_transient(url):
        body = live_client().fetch_bytes(url, **kwargs)
    if not body.strip():
        pytest.skip(f"Upstream returned an empty body: {url}")
    return body


def records_or_skip(data, source: str) -> list:
    """Return ``data`` for field checks; skip when upstream has no records today.

    A list is part of the contract, so anything else fails. An empty list is not: these
    "latest day only" endpoints legitimately return ``[]`` around holidays (TWSE
    t187ap42_L served ``[]`` for days after the 2026 Mid-Autumn long weekend). That says
    nothing about the interface, it just leaves no record to check fields on.
    """
    assert isinstance(data, list), f"{source} 應回傳 list，實際為 {type(data).__name__}"
    if not data:
        pytest.skip(f"{source} 目前沒有資料，無法驗證欄位（上游無資料，非 interface 變更）")
    return data


class _CapturingMCP:
    """Minimal stand-in for FastMCP that records the functions modules register.

    ``register_tools`` only ever needs ``.tool`` — either bare (``@mcp.tool``) or
    called with keywords (``mcp.tool(name=..., description=...)``). Capturing the
    registered callables lets tests exercise a tool end-to-end without spinning
    up a server. A failing tool raises ``ToolError`` (MCP ``isError``).
    """

    def __init__(self):
        self.tools = {}

    def tool(self, *args, **kwargs):
        if args and callable(args[0]):
            fn = args[0]
            self.tools[fn.__name__] = fn
            return fn

        name = kwargs.get("name")

        def decorator(fn):
            self.tools[name or fn.__name__] = fn
            return fn

        return decorator


def register_module_tools(module, client=None):
    """Register ``module``'s tools against a capturing MCP and return {name: fn}."""
    mcp = _CapturingMCP()
    module.register_tools(mcp, client or live_client())
    return mcp.tools
