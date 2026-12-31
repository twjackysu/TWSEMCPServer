"""utils/deadline.py 的單元測試：時間預算怎麼縮短請求、用完怎麼停，以及三條慢路徑都在預算內執行（不打外部網路）。"""

import threading
import time
from datetime import datetime

import pytest
import requests
import urllib3
from fastmcp.exceptions import ToolError

from tests.helpers import register_module_tools, scripted_server
from tools.analytics import price_tools, screening
from tools.etf import holdings, info, monthly_stats
from tools.history import institutional_amounts, margin_balance
from tools.mops import major_news, monthly_revenue
from tools.taifex import intraday
from tools.tdcc import shareholding_distribution as tdcc
from utils import deadline, http_transport, taifex
from utils.api_client import TWSEAPIClient, throttle_key
from utils.circuit_breaker import CircuitBreaker
from utils.deadline import request_timeout, time_budget
from utils.errors import DeadlineExceeded

pytestmark = pytest.mark.offline


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = _Clock()
    monkeypatch.setattr(deadline.time, "monotonic", fake)
    return fake


def test_no_budget_leaves_the_timeout_alone():
    assert request_timeout(30) == (30, False)


def test_budget_shortens_the_last_request_then_stops(clock):
    with time_budget(60, "可改指定日期"):
        assert request_timeout(30) == (30, False)
        clock.now += 45
        assert request_timeout(30) == (15, True)          # 只剩 15 秒：縮短，並標記是預算縮的
        clock.now += 15
        with pytest.raises(DeadlineExceeded, match=r"^超過 60 秒仍未完成（已送出 2 個請求）；可改指定日期$"):
            request_timeout(30)
    assert request_timeout(30) == (30, False)             # 離開區塊就沒有預算


def test_nested_budget_never_extends_the_outer_one(clock):
    with time_budget(10):
        clock.now += 8
        with time_budget(60):
            assert request_timeout(30) == (2, True)


def test_budget_belongs_to_its_own_thread(clock):
    seen = []
    with time_budget(1):
        clock.now += 5
        worker = threading.Thread(target=lambda: seen.append(request_timeout(30)))
        worker.start()
        worker.join()
    assert seen == [(30, False)], "另一個工具呼叫（另一條執行緒）不受這個預算影響"


def test_latest_day_walk_back_stops_at_its_budget(clock):
    calls = []

    def fetch(start, end):                                # 每一天都沒資料、每個請求要 25 秒
        request_timeout(30)
        calls.append(start)
        clock.now += 25
        return None

    with pytest.raises(DeadlineExceeded, match="超過 60 秒仍未完成（已送出 3 個請求）；可改指定日期"):
        taifex.fetch_period(fetch, "", "", 31)
    assert len(calls) == 3 < taifex.LATEST_LOOKBACK_DAYS


def test_a_period_query_has_no_walk_back_budget(clock):
    def fetch(start, end):
        assert deadline._current.get() is None
        return ["h"], [["r"]]

    assert taifex.fetch_period(fetch, "20261001", "20261002", 31)[0] == (["h"], [["r"]])


# ---------- 與 TWSEAPIClient 的整合（127.0.0.1） ----------

def test_slow_reply_past_the_budget_is_a_deadline_not_a_site_failure():
    with scripted_server((200, {}, b'{"late": true}', 2.0)) as (url, seen):
        client = TWSEAPIClient(request_interval=0, cache_ttl=0, breaker=CircuitBreaker(threshold=1))
        start = time.monotonic()
        with time_budget(0.3, "請稍後再試"):
            with pytest.raises(DeadlineExceeded, match="超過 0.3 秒仍未完成（已送出 1 個請求）"):
                client.fetch_json(url)
        assert time.monotonic() - start < 1.5, "要在預算到時就回來，不是等上游回完"
        assert client.fetch_json(url) == {"ok": True}, "預算用完不是網站的錯，circuit 不可因此打開"


def test_a_body_that_stalls_past_the_budget_is_a_deadline_too():
    with scripted_server((200, {"Content-Length": "1000000"}, b'{"half": ')) as (url, _seen):
        client = TWSEAPIClient(request_interval=0, cache_ttl=0, breaker=CircuitBreaker(threshold=1))
        with time_budget(0.3, "請稍後再試"), pytest.raises(DeadlineExceeded, match="超過 0.3 秒仍未完成"):
            client.fetch_json(url)
        client.breaker.check(throttle_key(url))  # 不算網站的失敗，circuit 沒打開


def test_no_request_is_sent_once_the_budget_is_spent():
    with scripted_server() as (url, seen):
        client = TWSEAPIClient(request_interval=0, cache_ttl=0)
        with time_budget(0.01):
            time.sleep(0.05)
            with pytest.raises(DeadlineExceeded, match="已送出 0 個請求"):
                client.fetch_json(url)
        assert seen == []


def test_retries_share_the_budget_instead_of_each_getting_the_full_timeout(monkeypatch):
    """連不上的網站會重試：每次重試若都拿到完整的剩餘時間，3 秒的預算實際會跑 12 秒."""
    attempts = []

    def refuse(self):
        attempts.append(self.timeout)
        time.sleep(self.timeout)
        raise urllib3.exceptions.ConnectTimeoutError(self, "connect timed out")

    monkeypatch.setattr(urllib3.connection.HTTPConnection, "_new_conn", refuse)
    monkeypatch.setattr(http_transport.UpstreamRetry, "MIN_BACKOFF", 0.05)
    monkeypatch.setattr(http_transport, "RETRY_BACKOFF_FACTOR", 0.05)
    monkeypatch.setattr(http_transport, "RETRY_JITTER", 0.0)
    client = TWSEAPIClient(request_interval=0, cache_ttl=0, breaker=CircuitBreaker(threshold=0))
    start = time.monotonic()
    with time_budget(1.0), pytest.raises((DeadlineExceeded, requests.ConnectionError)):
        client.fetch_json("http://127.0.0.1:9/", timeout=0.6)
    assert time.monotonic() - start < 1.3
    assert attempts[0] == 0.6 and attempts[1] < 0.4, "重試只能用預算剩下的時間"
    assert len(attempts) == 2, "預算用完就不再重試"


def test_waiting_for_another_request_to_the_same_site_counts_against_the_budget():
    client = TWSEAPIClient(request_interval=0, cache_ttl=0)
    lock = client._site_lock("127.0.0.1")
    with lock:                                            # 另一條執行緒的請求正佔著這個網站
        start = time.monotonic()
        with time_budget(0.1), pytest.raises(DeadlineExceeded):
            client.fetch_json("http://127.0.0.1:9/")
    assert time.monotonic() - start < 1
    assert not lock.locked()


# ---------- 會連續發出多個請求的工具都在預算內執行 ----------

class _BudgetProbe:
    """記下每次請求當下的預算，然後中止工具（不需要真的回資料）。"""

    def __init__(self):
        self.budgets = []

    def fetch_bytes(self, *args, **kwargs):
        budget = deadline._current.get()
        self.budgets.append(budget.seconds if budget else None)
        raise ConnectionError("probe")

    fetch_json = fetch_company_data = fetch_bytes

    def new_session(self, _url):
        return requests.Session()


def test_intraday_runs_under_its_budget():
    probe = _BudgetProbe()
    fn = register_module_tools(intraday, probe)["get_futures_intraday"]
    with pytest.raises(ToolError, match="查詢失敗"):
        fn()
    assert probe.budgets == [intraday.INTRADAY_BUDGET]


def test_tdcc_trend_runs_under_its_budget_and_the_latest_week_does_not():
    probe = _BudgetProbe()
    fn = register_module_tools(tdcc, probe)["get_shareholding_distribution"]
    for weeks in (4, 1):
        with pytest.raises(ToolError, match="查詢失敗"):
            fn("2330", weeks=weeks)
    assert probe.budgets == [tdcc.TREND_BUDGET, None]


@pytest.mark.parametrize("module, tool, kwargs, budget", [
    (price_tools, "get_adjusted_price_history", {"code": "2330"}, price_tools.PRICES_BUDGET),
    (price_tools, "get_technical_indicators", {"code": "2330"}, price_tools.PRICES_BUDGET),
    (screening, "get_stock_screener", {}, screening.SNAPSHOT_BUDGET),
    (screening, "get_industry_peers", {"code": "2330"}, screening.SNAPSHOT_BUDGET),
    (monthly_revenue, "get_company_monthly_revenue", {"code": "2330"}, monthly_revenue.REVENUE_BUDGET),
    (major_news, "get_company_major_news", {"code": "2330"}, major_news.NEWS_BUDGET),
    (major_news, "get_company_major_news", {}, major_news.NEWS_BUDGET),
    (margin_balance, "get_margin_balance", {"date": "20260927"}, margin_balance.LOOKUP_BUDGET),
    (holdings, "get_etf_holdings", {"code": "0050"}, holdings.HOLDINGS_BUDGET),
    (info, "get_etf_info", {"code": "0050"}, info.INFO_BUDGET),
    (institutional_amounts, "get_market_institutional_amounts_history", {"period": "week"}, institutional_amounts.AMOUNTS_BUDGET),
], ids=lambda value: value if isinstance(value, str) else "")
def test_tools_that_chain_requests_run_under_a_budget(module, tool, kwargs, budget):
    probe = _BudgetProbe()
    with pytest.raises(ToolError, match="查詢失敗"):
        register_module_tools(module, probe)[tool](**kwargs)
    assert probe.budgets == [budget]


def test_etf_history_runs_under_its_budget(monkeypatch):
    seen = []

    def history(*_args):
        seen.append(deadline._current.get().seconds)
        return []

    monkeypatch.setattr(monthly_stats, "report_months", lambda _client: ["202611", "202610"])
    monkeypatch.setattr(monthly_stats, "etf_month", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(monthly_stats, "monthly_history", history)
    assert "尚無月報資料" in register_module_tools(monthly_stats, _BudgetProbe())["get_etf_monthly_stats"]("0050")
    assert seen == [monthly_stats.HISTORY_BUDGET]


def test_budget_error_reaches_the_client_as_query_failed(monkeypatch):
    def spent(*args, **kwargs):
        raise DeadlineExceeded("超過 120 秒仍未完成（已送出 3 個請求）；已下載的交易日會快取，稍後再試會較快")

    client = TWSEAPIClient(request_interval=0, cache_ttl=0)
    monkeypatch.setattr(client, "fetch_bytes", spent)
    fn = register_module_tools(intraday, client)["get_futures_intraday"]
    with pytest.raises(ToolError, match=r"^查詢失敗: 超過 120 秒仍未完成"):
        fn()


def test_walk_back_label_is_unchanged_when_data_is_found(clock):
    today = taifex.taipei_today()
    _parsed, label = taifex.fetch_period(lambda s, e: (["h"], [["r"]]), "", "", 31)
    assert label == f"{today:%Y%m%d}（最新交易日）" and isinstance(today, datetime)
