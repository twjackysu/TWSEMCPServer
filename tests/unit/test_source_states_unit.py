"""來源沒給資料時，工具要讓呼叫端分得出是哪一種狀態（不打外部網路）：

- 來源說沒有資料 → 「查無…」，是正常回覆；
- 來源說自己在維護 → 「來源網站維護中」；
- 連不上、逾時、HTTP 403／429／5xx → 「來源網站目前無法連線（原因）」；
- 看不出原因的網頁 → 「非預期的網頁」，不猜。

後三種是錯誤（isError），都註明「不代表沒有資料」，也都不快取。
"""

import pytest
import requests
from fastmcp.exceptions import ToolError

from tests.helpers import scripted_server
from toolkit import handle_api_errors
from toolkit.decorators import describe_failure
from utils.api_client import TWSEAPIClient
from utils.circuit_breaker import CircuitBreaker
from utils.errors import UpstreamFormatError, UpstreamUnavailable, page_message

pytestmark = pytest.mark.offline

DOWN, NOT_NO_DATA = "來源網站目前無法連線", "不代表沒有資料"


@pytest.mark.parametrize("text, encoding", [
    ("系統維護中，請稍後再試", "utf-8"), ("網站維護中", "cp950"), ("本系統進行例行維護", "utf-8"), ("Site under maintenance", "utf-8"),
])
def test_a_page_that_says_maintenance(text, encoding):
    message = page_message(f"<html><body>{text}</body></html>".encode(encoding))
    assert message.startswith("來源網站維護中") and NOT_NO_DATA in message


@pytest.mark.parametrize("text", ["很抱歉，網頁不存在", "", "本網站由資訊部維護", "Copyright 2026"])
def test_a_page_that_does_not_say_why_is_not_called_maintenance(text):
    message = page_message(f"<html><body>{text}</body></html>".encode())
    assert "非預期的網頁" in message and NOT_NO_DATA in message


def _tool(url):
    client = TWSEAPIClient(request_interval=0, breaker=CircuitBreaker(threshold=0))
    return handle_api_errors()(lambda: client.fetch_json(url, timeout=0.3, cache_ttl=60))


@pytest.mark.parametrize("reply, expected", [
    ((200, {}, "<html>系統維護中</html>".encode()), "來源網站維護中"),
    ((200, {}, b"<html>hello</html>"), "非預期的網頁"),
    ((403, {}, b"<html>denied</html>"), DOWN),
    ((429, {}, b""), DOWN),
    ((200, {}, b"{}", 1.0), DOWN),                                # 沒有回應
    ((200, {"Content-Length": "1000000"}, b'{"half": '), DOWN),   # 傳到一半停住
], ids=["maintenance", "other page", "403", "429", "timeout", "stalled body"])
def test_what_the_caller_reads_and_that_the_next_call_asks_again(reply, expected):
    with scripted_server(reply) as (url, seen):
        tool = _tool(url)
        with pytest.raises(ToolError, match=f"^查詢失敗: .*{expected}.*{NOT_NO_DATA}"):
            tool()
        assert tool() == {"ok": True} and len(seen) == 2


def test_other_failures_keep_their_own_words():
    assert describe_failure(UpstreamFormatError("T86 找不到欄位")) == "T86 找不到欄位"
    assert describe_failure(UpstreamUnavailable("twse.com.tw 暫停連線")) == "twse.com.tw 暫停連線"
    assert describe_failure(requests.ConnectionError("refused")).startswith(DOWN)
