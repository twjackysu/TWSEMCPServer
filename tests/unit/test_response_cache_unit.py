"""TWSEAPIClient 的 fetch_json / fetch_bytes 回應快取（cache_ttl）單元測試（不打網路）。

快取只在工具明確傳 cache_ttl 時啟用（TDCC、國發會、央行、MOPS 這類大檔或易被限流的來源）。
這裡釘住：命中與過期、參數不同不共用、錯誤與壞回應不快取、全域停用、筆數與總位元組上限、過期即釋放、
呼叫端改不到快取內容。
"""

import json

import pytest
import requests

from tests.helpers import scripted_server
from utils.api_client import TWSEAPIClient, is_not_html, is_zip
from utils.circuit_breaker import CircuitBreaker
from utils.response_cache import ExpiringCache

pytestmark = pytest.mark.offline


class _Resp:
    def __init__(self, content: bytes):
        self.content = content

    def json(self):
        raise AssertionError("有 cache_ttl 時應走 bytes 再 json.loads 的路徑")


class _CountingClient(TWSEAPIClient):
    def __init__(self, cache_ttl=60, bodies=None):
        super().__init__(request_interval=0, cache_ttl=cache_ttl)
        self.calls = []
        self.bodies = bodies or {}

    def _request(self, url, params=None, headers=None, timeout=None, method="GET", data=None, json_body=None,
                 session=None, expect_json=False):
        self.calls.append((method, url, params, data, json_body))
        body = self.bodies.get(url, b'{"rows": [1, 2]}')
        if isinstance(body, Exception):
            raise body
        return _Resp(body)


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("utils.response_cache.time.monotonic", lambda: now[0])
    return now


def test_hit_within_ttl_and_refetch_after_expiry(clock):
    client = _CountingClient()
    client.fetch_json("https://x/a", params={"d": "1"}, cache_ttl=30)
    clock[0] += 29
    client.fetch_json("https://x/a", params={"d": "1"}, cache_ttl=30)
    assert len(client.calls) == 1
    clock[0] += 2
    client.fetch_json("https://x/a", params={"d": "1"}, cache_ttl=30)
    assert len(client.calls) == 2


def test_different_params_or_body_are_separate_entries(clock):
    client = _CountingClient()
    client.fetch_json("https://x/a", params={"d": "1"}, cache_ttl=30)
    client.fetch_json("https://x/a", params={"d": "2"}, cache_ttl=30)
    client.fetch_json("https://x/a", json_body={"year": "114"}, cache_ttl=30)
    client.fetch_json("https://x/a", json_body={"year": "115"}, cache_ttl=30)
    client.fetch_bytes("https://x/a", method="POST", data={"m": "09"}, cache_ttl=30)
    client.fetch_bytes("https://x/a", method="POST", data={"m": "10"}, cache_ttl=30)
    assert len(client.calls) == 6


def test_without_cache_ttl_every_call_hits_upstream(clock):
    client = _CountingClient()
    client.fetch_bytes("https://x/a")
    client.fetch_bytes("https://x/a")
    assert len(client.calls) == 2


def test_global_cache_off_disables_response_cache(clock):
    """TWSE_CACHE_TTL=0 要能關掉所有快取，包括工具自帶 cache_ttl 的呼叫."""
    client = _CountingClient(cache_ttl=0)
    client.fetch_bytes("https://x/a", cache_ttl=3600)
    client.fetch_bytes("https://x/a", cache_ttl=3600)
    assert len(client.calls) == 2


def test_failures_are_not_cached(clock):
    client = _CountingClient(bodies={"https://x/a": requests.ConnectionError("down")})
    with pytest.raises(requests.ConnectionError):
        client.fetch_bytes("https://x/a", cache_ttl=3600)
    client.bodies["https://x/a"] = b"ok"
    assert client.fetch_bytes("https://x/a", cache_ttl=3600) == b"ok"
    assert len(client.calls) == 2


def test_oldest_entry_is_evicted_at_capacity(clock):
    client = _CountingClient()
    client._response_cache.max_entries = 2
    for d in ("1", "2", "3"):
        client.fetch_json("https://x/a", params={"d": d}, cache_ttl=30)
    client.fetch_json("https://x/a", params={"d": "3"}, cache_ttl=30)  # 仍在快取
    client.fetch_json("https://x/a", params={"d": "1"}, cache_ttl=30)  # 已被淘汰
    assert len(client.calls) == 4
    assert len(client._response_cache) == 2


def test_openapi_lists_share_the_bounded_cache(clock):
    """fetch_data 的清單曾放在另一個沒有上限的快取：權證清單一份解析後就佔 84 MB."""
    client = _CountingClient(bodies={f"https://openapi.twse.com.tw/v1/{n}": b'[{"Code": "%d"}]' % n for n in range(4)})
    client._response_cache.max_size = 40  # 放得下兩份
    for n in (0, 1, 2, 2):
        assert client.fetch_data(f"/{n}") == [{"Code": str(n)}]
    assert len(client.calls) == 3 and len(client._response_cache) == 2
    client.fetch_data("/0")
    assert len(client.calls) == 4, "最舊的一份已被淘汰"


def test_callers_cannot_mutate_cached_data(clock):
    client = _CountingClient()
    first = client.fetch_json("https://x/a", cache_ttl=30)
    first["rows"].append(99)
    assert client.fetch_json("https://x/a", cache_ttl=30) == {"rows": [1, 2]}


# ---------- HTTP 200 但內容不能用：來源恢復後要馬上恢復，不能等 TTL ----------

HTML = b"<html><body>maintenance</body></html>"


@pytest.mark.parametrize("bad", [HTML, b"", b"a,b\r\n1,2\r\n"], ids=["html", "empty", "csv"])
def test_a_reply_that_is_not_json_is_not_cached(bad):
    with scripted_server((200, {}, bad)) as (url, seen):
        client = TWSEAPIClient(request_interval=0, breaker=CircuitBreaker(threshold=0))
        with pytest.raises(json.JSONDecodeError, match="回應不是合法 JSON|來源網站回傳非預期的網頁"):
            client.fetch_json(url, cache_ttl=600)
        assert client.fetch_json(url, cache_ttl=600) == {"ok": True}
        assert client.fetch_json(url, cache_ttl=600) == {"ok": True}
    assert len(seen) == 2, "好的回應才進快取"


@pytest.mark.parametrize("bad, cache_if", [
    (b"<html>THE PAGE CANNOT BE ACCESSED! FOR SECURITY REASONS</html>", None),
    (b"", None), (HTML, is_zip), (HTML, is_not_html), (b"\xef\xbb\xbf\r\n<!DOCTYPE html>", is_not_html),
], ids=["block page", "empty", "not a zip", "html for csv", "html after a BOM"])
def test_an_unusable_body_is_returned_but_not_cached(bad, cache_if):
    options = {"cache_if": cache_if} if cache_if else {}
    with scripted_server((200, {}, bad), (200, {}, b"PK-good")) as (url, seen):
        client = TWSEAPIClient(request_interval=0, breaker=CircuitBreaker(threshold=0))
        bodies = [client.fetch_bytes(url, cache_ttl=600, **options) for _ in range(3)]
    assert bodies == [bad, b"PK-good", b"PK-good"] and len(seen) == 2


# ---------- 記憶體 ----------

def test_total_size_is_bounded_not_only_the_number_of_entries(clock):
    cache = ExpiringCache(max_entries=100, max_size=10, size_of=len)
    for key in "abc":
        cache.put(key, b"1234", ttl=60)
    assert (cache.get("a", 60), cache.get("b", 60), cache.get("c", 60)) == (None, b"1234", b"1234")
    cache.put("huge", b"x" * 11, ttl=60)                     # 單筆就超過上限：不存，也不必清掉別人
    assert cache.get("huge", 60) is None and len(cache) == 2
    cache.put("b", b"12345678", ttl=60)                      # 覆寫同一筆要先扣掉舊的大小
    assert cache.get("b", 60) == b"12345678" and len(cache) == 1


def test_expired_entries_are_released_when_something_else_is_stored(clock):
    cache = ExpiringCache()
    cache.put("warrants", ["big list"], ttl=60)
    clock[0] += 61
    cache.put("other", [], ttl=60)
    assert len(cache) == 1


def test_openapi_lists_are_cached_and_each_caller_gets_its_own_list(clock):
    client = _CountingClient(bodies={"https://x/list": b'[{"Code": "1"}, {"Code": "2"}]'})
    client.base_url = "https://x"
    client.fetch_data("/list").clear()
    assert [r["Code"] for r in client.fetch_data("/list")] == ["1", "2"] and len(client.calls) == 1
    clock[0] += 61
    client.fetch_data("/list")
    assert len(client.calls) == 2
