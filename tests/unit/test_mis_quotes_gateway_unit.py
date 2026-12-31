"""sources/twse/mis_quotes.py 與 get_realtime_quote（不打網路）。樣本是 2026-12-31 擷取的回應。"""

from decimal import Decimal

import pytest

from sources.twse.mis_quotes import realtime_quotes
from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools.realtime import stock_info
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline

TSMC = {"c": "2330", "n": "台積電", "ex": "tse", "d": "20261231", "t": "13:30:00", "z": "2150.0000", "o": "2140.0000",
        "h": "2165.0000", "l": "2135.0000", "y": "2175.0000", "v": "17038", "u": "2390.0000", "w": "1960.0000",
        "a": "2155.0000_2160.0000_", "f": "388_470_", "b": "2150.0000_2145.0000_", "g": "119_279_"}
PLACEHOLDER = {"tv": "-", "s": "-", "c": "", "z": "-"}


def _client(items, seen=None):
    def route(params, _body):
        if seen is not None:
            seen.append(params["ex_ch"])
        return {"msgArray": [items.get(channel, PLACEHOLDER) for channel in params["ex_ch"].split("|")], "rtcode": "0000"}

    return OfflineClient({"/getStockInfo.jsp": route})


def test_quote_is_typed_and_placeholders_are_left_out():
    (q,) = realtime_quotes(_client({"tse_2330.tw": TSMC}), "tse", ["2330", "6488"])
    assert (q.code, q.name, q.market, q.price, q.previous_close, q.volume) == (
        "2330", "台積電", "tse", Decimal("2150.0000"), Decimal("2175.0000"), 17038)
    assert q.asks == ((Decimal("2155.0000"), 388), (Decimal("2160.0000"), 470)) and len(q.bids) == 2


def test_before_the_first_trade_and_a_locked_limit():
    """還沒成交時 z 是 "-"；漲停鎖死時賣方五檔是 "-"。"""
    (q,) = realtime_quotes(_client({"tse_2330.tw": {**TSMC, "z": "-", "o": "-", "h": "-", "l": "-", "v": "-", "a": "-", "f": "-"}}),
                           "tse", ["2330"])
    assert (q.price, q.open, q.volume, q.asks) == (None, None, None, ())


def test_changed_reply_is_a_format_error():
    with pytest.raises(UpstreamFormatError, match="msgArray"):
        realtime_quotes(OfflineClient({"/getStockInfo.jsp": {"rtcode": "0000"}}), "tse", ["2330"])
    with pytest.raises(UpstreamFormatError, match="'z'"):
        realtime_quotes(_client({"tse_2330.tw": {k: v for k, v in TSMC.items() if k != "z"}}), "tse", ["2330"])


def test_tool_asks_the_otc_market_only_for_what_the_listed_one_lacks():
    seen = []
    items = {"tse_2330.tw": TSMC, "otc_6488.tw": {**TSMC, "c": "6488", "n": "環球晶", "ex": "otc"}}
    fn = register_module_tools(stock_info, _client(items, seen))["get_realtime_quote"]
    text = fn(["2330", "6488", "2330", "9999"])
    assert seen == ["tse_2330.tw|tse_6488.tw|tse_9999.tw", "otc_6488.tw|otc_9999.tw"]  # 重複的代號只查一次
    assert "【即時報價】（共 2 支）" in text and text.endswith("查無：9999")
    assert ("2330 台積電 [上市] | 成交: 2150.0000 | 開: 2140.0000 | 高: 2165.0000 | 低: 2135.0000 | 昨收: 2175.0000 | "
            "量: 17038張 | 漲跌: -25.00 (-1.15%) | 漲停: 2390.0000 | 跌停: 1960.0000 | 20261231 13:30:00") in text
    assert "  賣五檔: 2155.0000(388張) / 2160.0000(470張)" in text and "6488 環球晶 [上櫃]" in text
    seen.clear()
    assert "查無" not in fn(["2330"]) and seen == ["tse_2330.tw"]
