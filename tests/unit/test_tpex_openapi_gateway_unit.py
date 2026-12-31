"""sources/tpex/openapi.py 與讀它的上櫃工具（不打網路）。樣本是 2026-12-31 擷取的回應。"""

from decimal import Decimal

import pytest
from fastmcp.exceptions import ToolError

from sources.tpex.openapi import otc_daily_closes, otc_disposals, otc_index_days, otc_odd_lots, otc_warnings
from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools.otc import daily_close, index, odd_lot, trading_halt
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline

DAILY_CLOSE = {"Date": "1151230", "SecuritiesCompanyCode": "00411A", "CompanyName": "主動統一前沿科技", "Close": "9.88",
               "Change": "-0.01 ", "Open": "9.88", "High": "9.89", "Low": "9.81", "Average": "9.84", "TradingShares": "3543663",
               "TransactionAmount": "34869083", "TransactionNumber": "470", "LatestBidPrice": "9.88"}
NO_TRADE = {**DAILY_CLOSE, "SecuritiesCompanyCode": "6488", "CompanyName": "環球晶", "Close": " ---", "Change": "--- ",
            "Open": "---", "High": "---", "Low": "---", "Average": "---", "TradingShares": "0", "TransactionAmount": "0",
            "TransactionNumber": "0"}
INDEX_DAY = {"Date": "20261201", "Open": "305.59", "High": "321.41", "Low": "305.59", "Close": "317.46", "Change": "14.37"}
ODD_LOT = {"Date": "1151231", "SecuritiesCompanyCode": "00411A", "CompanyName": "主動統一前沿科技", "TradeVolume": "3382",
           "NumberOfTransactions": "15", "TradeAmount": "33780", "Price": "9.99", "LastBestBidPrice": "9.98",
           "LastBestBidVolume": "2848", "LastBestAskPrice": "9.99", "LastBestAskVolume": "1386"}
WARNING = {"Date": "1151230", "SecuritiesCompanyCode": "1815", "CompanyName": "富喬", "TradingInformation": "最近六個營業日（第十三款)",
           "ClosePrice": "87.80", "PriceEarningRatio": "21.41"}
DISPOSAL = {"Date": "1151230", "SecuritiesCompanyCode": "5353", "CompanyName": "台林", "DispositionPeriod": "1151231~1160107",
            "DispositionReasons": "連續3個營業日", "DisposalCondition": "* 處置措施：(1)以人工管制之撮合終端機執行撮合作業"}
ROUTES = {
    "/tpex_mainboard_daily_close_quotes": [DAILY_CLOSE, NO_TRADE],
    "/tpex_index": [INDEX_DAY],
    "/tpex_odd_stock": [ODD_LOT],
    "/tpex_trading_warning_information": [WARNING, {**WARNING, "SecuritiesCompanyCode": "3089", "PriceEarningRatio": "N/A"}],
    "/tpex_disposal_information": [DISPOSAL],
}


def test_records_are_typed():
    client = OfflineClient(ROUTES)
    traded, idle = otc_daily_closes(client)
    assert (traded.date, traded.code, traded.close, traded.change, traded.average, traded.volume, traded.transactions) == (
        "1151230", "00411A", Decimal("9.88"), "-0.01", Decimal("9.84"), 3543663, 470)
    assert (idle.close, idle.open, idle.average, idle.change, idle.volume) == (None, None, None, "---", 0)
    (day,) = otc_index_days(client)
    assert (day.date, day.open, day.high, day.low, day.close, day.change) == (
        "20261201", Decimal("305.59"), Decimal("321.41"), Decimal("305.59"), Decimal("317.46"), Decimal("14.37"))
    (lot,) = otc_odd_lots(client)
    assert (lot.price, lot.volume, lot.value, lot.bid, lot.bid_volume, lot.ask, lot.ask_volume) == (
        Decimal("9.99"), 3382, 33780, Decimal("9.98"), 2848, Decimal("9.99"), 1386)
    profit, loss = otc_warnings(client)
    assert (profit.close, profit.pe, loss.pe) == (Decimal("87.80"), Decimal("21.41"), None)
    (disposal,) = otc_disposals(client)
    assert (disposal.code, disposal.period, disposal.reason) == ("5353", "1151231~1160107", "連續3個營業日")


@pytest.mark.parametrize("gateway, endpoint, field", [
    (otc_daily_closes, "/tpex_mainboard_daily_close_quotes", "Average"), (otc_index_days, "/tpex_index", "Close"),
    (otc_odd_lots, "/tpex_odd_stock", "LastBestBidPrice"), (otc_warnings, "/tpex_trading_warning_information", "ClosePrice"),
    (otc_disposals, "/tpex_disposal_information", "DisposalCondition"),
])
def test_a_field_that_is_gone_is_a_format_error(gateway, endpoint, field):
    record = {k: v for k, v in ROUTES[endpoint][0].items() if k != field}
    with pytest.raises(UpstreamFormatError, match=field):
        gateway(OfflineClient({endpoint: [record]}))
    assert gateway(OfflineClient({endpoint: []})) == []


def _tool(module, name):
    return register_module_tools(module, OfflineClient(ROUTES))[name]


def test_otc_tools_print_the_records():
    quotes = _tool(daily_close, "get_otc_daily")
    assert quotes().splitlines()[0] == "【上櫃市場收盤行情 1151230】（共 2 筆）"
    assert ("00411A 主動統一前沿科技 | 收: 9.88 | 漲跌: -0.01 | 開: 9.88 | 高: 9.89 | 低: 9.81 | 均價: 9.84 | 量: 3543663 | "
            "金額: 34869083 | 筆數: 470") in quotes()
    assert "6488 環球晶 | 收: --- | 漲跌: --- | 開: ---" in quotes(stock_no="6488")
    assert quotes(name="環球") == quotes(stock_no="6488") and "查無名稱包含「台積」" in quotes(name="台積")
    assert "20261201 | 開: 305.59 | 高: 321.41 | 低: 305.59 | 收: 317.46 | 漲跌: 14.37" in _tool(index, "get_otc_index")()
    assert "價: 9.99 | 股數: 3382 | 金額: 33780 | 最佳買: 9.98（2848 股） | 最佳賣: 9.99（1386 股）" in _tool(odd_lot, "get_otc_odd_lot")()


def test_warning_and_disposal_tools_give_what_their_descriptions_promise():
    warnings = _tool(trading_halt, "get_otc_warning_stocks")
    assert "1815 富喬 | 收盤: 87.80 | 本益比: 21.41 | 注意事由: 最近六個營業日" in warnings() and "本益比: -" in warnings("3089")
    assert "不在注意名單" in warnings("9999")
    disposals = _tool(trading_halt, "get_otc_disposal_stocks")
    assert "5353 台林 | 處置期間: 1151231~1160107 | 原因: 連續3個營業日" in disposals() and "處置措施" not in disposals()
    assert "處置措施：(1)以人工管制" in disposals("5353")  # 查單檔才附公告全文


def test_changed_format_reaches_the_client_as_an_error():
    fn = register_module_tools(index, OfflineClient({"/tpex_index": [{"Date": "20261201"}]}))["get_otc_index"]
    with pytest.raises(ToolError, match="欄位已變更"):
        fn()
