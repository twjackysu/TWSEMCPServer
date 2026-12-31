"""sources/taifex/openapi.py 與讀它的期交所工具（不打網路）。樣本是 2026-12-31 擷取的回應。"""

from decimal import Decimal

import pytest

from sources.taifex import openapi
from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools.taifex import margin, options_analytics, trading_statistics
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline

DELTA = {"Contract": "TXO", "CallPut": "買權", "ContractMonth(Week)": "202701W1", "StrikePrice": "23000.0", "Delta": "0.9863",
         "ContractSettlementDay": "20270106"}
OI = {"Date": "20261230", "OpenInterest": "101755", "PreviousDay": "20261229", "PreviousDayOpenInterest": "162594",
      "Change": "-60839"}
INDEX_MARGIN = {"Contract": "臺股期貨", "ClearingMargin": "519000", "MaintenanceMargin": "538000", "InitialMargin": "701000",
                "Date": "20261230"}
STOCK_MARGIN = {"Contract": "CAF", "UnderlyingSecurityCode": "1303", "ContractName": "南亞期貨", "GroupLevel": "級距3",
                "ClearingMarginRate": "15.00%", "MaintenanceMarginRate": "15.53%", "InitialMarginRate": "20.25%",
                "Date": "20261230"}
ANNUAL = {"YYYY": "1998", "Contract": "TX", "ContractName": "臺股期貨", "Volume": "277908", "NumberOfTradingDays": "125",
          "AvgDailyTradingVolume": "2223", "ProductCategory": "指數期貨"}
# 第 n 個交易人別：買 n1、賣 n2
MONTHLY = {"YYYYMM": "202611", "ContactName": "股價指數期貨", "TotalVolume": "28675352", "MonthEndOpenInterest": "249312",
           **{f"{column}({side})": f"{n}{digit}" for n, (column, _label) in enumerate(openapi.INVESTORS, 1)
              for side, digit in (("Buy", 1), ("Sell", 2))}}
SSF = {"Contract": "CAF", "UnderlyingStock": "南亞塑膠工業股份有限公司", "StockCode": "1303", "StockName": "南亞"}
ROUTES = {"/DailyOptionsDelta": [DELTA], "/va01": [OI], "/IndexFuturesAndOptionsMargining": [INDEX_MARGIN],
          "/SingleStockFuturesMargining": [STOCK_MARGIN], "/AnnualTradingVolume": [ANNUAL],
          "/MonthlyTradingStatisticsFutures": [MONTHLY], "/SSFLists": [SSF, {**SSF, "Contract": "CDF", "StockCode": "2330"}]}


def test_records_are_typed():
    client = OfflineClient(ROUTES)
    assert openapi.option_deltas(client) == [
        openapi.OptionDelta("TXO", "買權", "202701W1", Decimal("23000.0"), Decimal("0.9863"), "20270106")]
    assert openapi.index_options_oi_change(client) == openapi.OpenInterestChange("20261230", 101755, "20261229", 162594, -60839)
    assert openapi.index_margins(client) == [openapi.IndexMargin("20261230", "臺股期貨", *map(Decimal, (519000, 538000, 701000)))]
    assert openapi.stock_futures_margins(client) == [
        openapi.StockFuturesMargin("20261230", "CAF", "1303", "南亞期貨", "級距3", "15.00%", "15.53%", "20.25%")]
    assert openapi.annual_volumes(client) == [openapi.AnnualVolume("1998", "TX", "臺股期貨", 277908, 125, 2223)]
    assert openapi.stock_futures(client, "1303") == [openapi.StockFutures("CAF", "1303", "南亞")]


def test_monthly_statistics_name_the_investors_as_taifex_does():
    """swagger：ProprietaryTraders 是期貨自營商、Brokers-…-SecuritiesDealers 是證券自營商；以前兩個標反了."""
    (month,) = openapi.monthly_statistics(OfflineClient(ROUTES), "futures")
    assert (month.month, month.product, month.total, month.open_interest) == ("202611", "股價指數期貨", 28675352, 249312)
    assert [(i.investor, i.buy, i.sell) for i in month.investors] == [
        ("自然人（散戶）", 11, 12), ("期貨自營商", 21, 22), ("證券自營商", 31, 32), ("證券投信", 41, 42), ("外資及陸資", 51, 52),
        ("期貨經理及信託基金", 61, 62), ("其他機構投資人", 71, 72)]
    assert dict(openapi.INVESTORS)["ProprietaryTraders"] == "期貨自營商"


@pytest.mark.parametrize("gateway, endpoint, field", [
    (openapi.option_deltas, "/DailyOptionsDelta", "ContractSettlementDay"), (openapi.index_options_oi_change, "/va01", "Change"),
    (openapi.index_margins, "/IndexFuturesAndOptionsMargining", "InitialMargin"),
    (openapi.stock_futures_margins, "/SingleStockFuturesMargining", "GroupLevel"),
    (openapi.annual_volumes, "/AnnualTradingVolume", "Volume"),
    (lambda c: openapi.monthly_statistics(c, "futures"), "/MonthlyTradingStatisticsFutures", "Brokers-Individual"),
    (lambda c: openapi.stock_futures(c, "1303"), "/SSFLists", "StockCode"),
])
def test_a_field_that_is_gone_is_a_format_error(gateway, endpoint, field):
    record = {k: v for k, v in ROUTES[endpoint][0].items() if not k.startswith(field)}
    with pytest.raises(UpstreamFormatError, match=field):
        gateway(OfflineClient({endpoint: [record]}))
    assert not gateway(OfflineClient({endpoint: []}))


def _tool(module, name):
    return register_module_tools(module, OfflineClient(ROUTES))[name]


def test_taifex_tools_print_the_records():
    delta = _tool(options_analytics, "get_options_delta")
    assert "【選擇權 Delta 值】TXO | 到期月份:202701W1 | 結算日:20270106" in delta("txo", "202701w1")
    assert "買權 履約價: 23000.0  Delta:0.9863" in delta("TXO", "202701W1")
    assert "可用到期月份（共 1 個）" in delta() and "查無契約 ZZZ" in delta("ZZZ") and "可用選擇權契約代碼" in delta("")
    oi = _tool(options_analytics, "get_options_oi_change")()
    assert "今日（20261230）未平倉量：101755" in oi and "增減：▼ -60839" in oi
    index = _tool(margin, "get_index_futures_margin")
    assert "▶ 臺股期貨\n  結算保證金: 519000 元\n  維持保證金: 538000 元\n  原始保證金: 701000 元" in index()
    assert index("臺股") == index() and "可用商品：\n臺股期貨" in index("黃金")
    stock = _tool(margin, "get_stock_futures_margin")
    assert "▶ CAF（1303 南亞期貨）級距3\n  結算保證金率: 15.00%  維持: 15.53%  原始: 20.25%" in stock("1303")
    assert stock("CAF") == stock("1303") and "查無股票代號或契約代碼「2330」" in stock("2330")
    annual = _tool(trading_statistics, "get_annual_trading_volume")
    assert "[1998] TX（臺股期貨）\n  年成交量:277908  交易日數:125  平均日成交量:2223" in annual("tx")
    assert "查無契約 ZZ。可用代碼：TX" in annual("zz")
