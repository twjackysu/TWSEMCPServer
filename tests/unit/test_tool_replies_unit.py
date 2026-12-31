"""工具回覆的共同規則（不打網路）：來源沒有資料時要說明，買賣權篩選兩種寫法都有效，查最新交易日要跨得過春節，
還有下一頁的提示只能出現在真的能翻頁的工具。
"""

import asyncio
import inspect
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastmcp import FastMCP

import tools
from sources.taifex.institutional import Positions
from sources.twse.mi_margn import MarginDay
from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools import other
from tools.history import margin_balance
from tools.taifex import daily_market_report, institutional_details, large_traders_oi, options_analytics
from utils import taifex
from utils.taifex import is_side

pytestmark = pytest.mark.offline


# ---------- 沒有資料時 ----------

class _EmptyClient(OfflineClient):
    """每個 OpenAPI 端點都回空清單。"""

    def __init__(self):
        super().__init__({"": []})


def test_every_openapi_tool_says_so_when_the_source_has_no_data():
    """空字串讓呼叫端分不清是查無資料還是工具壞掉。"""
    mcp = FastMCP("probe")
    tools.register_all_tools(mcp, _EmptyClient())
    openapi = tuple(tools.OPENAPI_PACKAGES)
    checked, silent = 0, []
    for tool in asyncio.run(mcp.list_tools()):
        module = inspect.unwrap(tool.fn).__module__
        if not (module.startswith(openapi) or module == "toolkit.factory"):
            continue
        required = tool.parameters.get("required", [])
        reply = tool.fn(**{name: "9999" for name in required})
        checked += 1
        if not (reply.startswith(("查無", "目前沒有")) or "沒有" in reply):
            silent.append(f"{tool.name}: {reply!r}")
    assert checked >= 100
    assert not silent, silent


# ---------- 買權／賣權 ----------

ROW = {"day": datetime(2026, 12, 30).date(), "contract": "TXO", "name": "臺指選擇權"}


def _quote(side):
    return SimpleNamespace(**ROW, month="202701", call_put=side, strike=23000, session="一般", open=1, high=1, low=1,
                           close=1, volume=9, settlement=1, open_interest=1, best_bid=1, best_ask=1)


def _large(side):
    return SimpleNamespace(**ROW, month="202701", call_put=side, trader_type="0", top5_buy=1, top5_sell=1, top10_buy=1,
                           top10_sell=1, market_oi=1)


def _delta(side):
    return {"Contract": "TXO", "ContractMonth(Week)": "202701", "CallPut": side, "StrikePrice": "23000", "Delta": "0.5",
            "ContractSettlementDay": "20270120"}


def _positions(side):
    return SimpleNamespace(**ROW, call_put=side, identity="外資及陸資", positions=Positions(*[1] * 12))


@pytest.mark.parametrize("wanted, kept, dropped", [("買權", "買權", "賣權"), ("CALL", "買權", "賣權"),
                                                   ("賣權", "賣權", "買權"), ("PUT", "賣權", "買權")])
def test_call_put_filters_in_either_vocabulary(monkeypatch, wanted, kept, dropped):
    """以前填另一套寫法會被忽略（買賣權都回）或回「有成交共 0 筆」。"""
    monkeypatch.setattr(daily_market_report, "option_quotes", lambda *_a: [_quote("買權"), _quote("賣權")])
    monkeypatch.setattr(large_traders_oi, "option_large_traders", lambda *_a: [_large("買權"), _large("賣權")])
    delta = OfflineClient({"/DailyOptionsDelta": [_delta("買權"), _delta("賣權")]})
    replies = [
        register_module_tools(daily_market_report, OfflineClient({}))["get_daily_options_market_report"](
            start_date="20261230", call_put=wanted),
        register_module_tools(large_traders_oi, OfflineClient({}))["get_large_traders_options_oi"](
            start_date="20261230", call_put=wanted),
        register_module_tools(options_analytics, delta)["get_options_delta"](contract_month="202701", call_put=wanted),
    ]
    for reply in replies:
        rows = "\n".join(reply.splitlines()[1:])
        assert kept in rows and dropped not in rows, reply


@pytest.mark.parametrize("wanted, title", [("買權", "TXO CALL"), ("PUT", "TXO PUT")])
def test_institutional_calls_and_puts_take_the_chinese_names_too(monkeypatch, wanted, title):
    monkeypatch.setattr(institutional_details, "calls_puts_positions", lambda *_a: [_positions("CALL"), _positions("PUT")])
    fn = register_module_tools(institutional_details, OfflineClient({}))["get_institutional_traders_calls_puts"]
    headings = [line for line in fn(start_date="20261230", call_put=wanted).splitlines() if line.startswith("▶")]
    assert headings == [f"▶ 2026/12/30 {title}"]


def test_no_side_means_both():
    assert is_side("買權", "") and is_side("PUT", "")


# ---------- 春節：2026-02-11 封關、02-23 開市 ----------

def test_margin_balance_walks_back_over_the_lunar_new_year(monkeypatch):
    asked = []

    def balances(_client, date=""):
        asked.append(date)
        return MarginDay(date=date, totals=[], balances=[]) if date <= "20260211" else None

    monkeypatch.setattr(margin_balance, "margin_balances", balances)
    fn = register_module_tools(margin_balance, OfflineClient({}))["get_margin_balance"]
    assert "20260211" in fn(date="20260223") and asked[-1] == "20260211"


def test_latest_taifex_day_is_found_before_the_first_day_after_new_year_is_published(monkeypatch):
    monkeypatch.setattr(taifex, "taipei_today", lambda: datetime(2026, 2, 23))
    rows, label = taifex.fetch_period(
        lambda start, _end: ["row"] if start <= datetime(2026, 2, 11) else None, "", "", 31)
    assert rows == ["row"] and label == "20260211（最新交易日）"


# ---------- 翻頁提示 ----------

def test_every_bond_row_can_be_reached():
    """清單有 290 筆；以前只列前 50 筆，還叫人用這支工具沒有的 offset。"""
    rows = [{"Name": f"債{i}", "Code": f"A{i:03d}", "StartingDate": "20260101"} for i in range(60)]
    fn = register_module_tools(other, OfflineClient({"/exchangeReport/BFI61U": rows}))["get_central_depository_bond_redemption"]
    assert "使用 offset=50 查看更多" in fn() and "A059" in fn(offset=50)


def test_the_holiday_schedule_is_never_cut():
    rows = [{"Name": f"假日{i}", "Date": "1160101", "Weekday": "五", "Description": ""} for i in range(60)]
    fn = register_module_tools(other, OfflineClient({"/holidaySchedule/holidaySchedule": rows}))["get_market_holiday_schedule"]
    assert "假日59" in fn() and "offset" not in fn()
