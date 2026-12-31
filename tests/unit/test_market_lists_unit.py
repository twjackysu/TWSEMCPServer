"""tools/trading/market.py、tools/broker.py、tools/market/indices.py 的清單（不打網路）；欄位與格式取自 2026-12-31 的回應，部分數值與人名經簡化。"""

import pytest

from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools import broker
from tools.company import basic_info
from tools.market import indices
from tools.trading import market, warrants

pytestmark = pytest.mark.offline


def _reply(module, endpoint, rows, tool, **kwargs):
    return register_module_tools(module, OfflineClient({endpoint: rows}))[tool](**kwargs)


SUSPENSION = {"Code": "2454", "Name": "聯發科", "StartDate": "1151230", "EndDate": "1160106", "Reason": "除息"}


@pytest.mark.parametrize("module, endpoint, tool, row, line", [
    (market, "/exchangeReport/TWTBAU1", "get_suspended_day_trading_announcement", SUSPENSION,
     "- 聯發科 (2454): 1151230～1160106, 原因 除息"),
    (market, "/exchangeReport/BFI84U", "get_margin_loan_restrictions_announcement", SUSPENSION,
     "- 聯發科 (2454): 1151230～1160106, 原因 除息"),
    (market, "/block/BFIAUU_d", "get_block_trades_daily",
     {"Date": "1151201", "Class": "配對交易", "Type": "單一證券", "TradeVolume": "4213000", "MarketSharePer": "0.18", "TradeValue": "9"},
     "- 1151201 配對交易／單一證券: 成交量 4213000, 占市場比重 0.18%, 總成交金額 9"),
    (market, "/block/BFIAUU_m", "get_block_trades_monthly",
     {"Month": "11501", "Class": "逐筆交易", "TradeVolume": "5436000", "MarketSharePer": "0.00", "TradeValue": "9"},
     "- 11501 逐筆交易: 成交量 5436000, 占市場比重 0.00%, 總成交金額 9"),
    (market, "/exchangeReport/TWT85U", "get_securities_trading_changes",
     {"Code": "3593", "Name": "力銘", "PeriodicCallAuctionTrading": "**"}, "- 力銘 (3593): 變更交易方法，並採分盤集合競價"),
    (market, "/exchangeReport/TWT85U", "get_securities_trading_changes",
     {"Code": "1213", "Name": "大飲", "PeriodicCallAuctionTrading": "  "}, "- 大飲 (1213): 變更交易方法"),
    (basic_info, "/announcement/punish", "get_market_disposal_stocks",
     {"Code": "5388", "Name": "中磊", "Date": "1151229", "DispositionPeriod": "115/12/30～116/01/08", "DispositionMeasures": "第一次處置",
      "ReasonsOfDisposition": "連續三次"},
     "- 中磊 (5388): 處置期間 115/12/30～116/01/08 | 第一次處置 | 原因 連續三次 | 公布日期 1151229"),
])
def test_the_columns_a_reader_needs_are_shown(module, endpoint, tool, row, line):
    assert line in _reply(module, endpoint, [row], tool).splitlines()


def test_first_five_days_names_the_stock_not_the_underwriter():
    """Code / Name 是承銷商；以前印成「凱基 (11): 承銷價 96.13」."""
    row = {"SecurCode": "7874", "SecurName": "禾碩康-KY", "1stTradingDate": "1151222", "5thTradingDate": "1151229",
           "PriceUnderwritten": "96.13", "Code": "11", "Name": "凱基", "BuySell": "B", "TradingPrice": "95.8000",
           "TradingVolume": "78", "AccTradingVolume": "78"}
    tool = "get_stocks_no_price_change_first_five_days"
    text = _reply(market, "/exchangeReport/TWT88U", [row, {**row, "Name": "", "Code": ""}], tool, name="禾碩康")
    assert "- 禾碩康-KY (7874): 1151222～1151229, 承銷價 96.13 | 承銷商 凱基 買進: 成交價 95.8000, 成交數量 78, 累積 78\n" in text
    assert text.endswith("- 禾碩康-KY (7874): 1151222～1151229, 承銷價 96.13\n")


@pytest.mark.parametrize("module, endpoint, tool, row", [
    (market, "/Announcement/BFZFZU_T", "get_financial_program_abnormal_recommendations",
     {"Number": "0", "Code": "", "Name": "", "Date": "1151230"}),
    (warrants, "/opendata/t187ap43_L", "get_warrant_trader_count", {"出表日期": "1151212", "日期": "", "人數": ""}),
])
def test_a_placeholder_row_is_no_data(module, endpoint, tool, row):
    assert _reply(module, endpoint, [row], tool).startswith("目前沒有")


def test_the_island_index_joins_both_lists_by_day():
    client = OfflineClient({
        "/indicesReport/FRMSA": [{"Date": "1151230", "FormosaIndex": "42993.89", "FormosaTotalReturnIndex": "66997.12"},
                                 {"Date": "1151229", "FormosaIndex": "42689.72", "FormosaTotalReturnIndex": "66522.78"}],
        "/exchangeReport/MI_INDEX4": [{"Date": "1151230", "TradeValue": "9", "FormosaIndex": "42993.89", "Change": "304.17"}]})
    assert register_module_tools(indices, client)["get_taiwan_island_index_history"]() == (
        "共有 2 筆寶島股價指數歷史資料：\n\n"
        "- 1151229: 寶島股價指數 42689.72（N/A）| 報酬指數 66522.78 | 上市上櫃成交金額 N/A 元\n"
        "- 1151230: 寶島股價指數 42993.89（304.17）| 報酬指數 66997.12 | 上市上櫃成交金額 9 元\n")
    empty = OfflineClient({"/indicesReport/FRMSA": [], "/exchangeReport/MI_INDEX4": []})
    assert register_module_tools(indices, empty)["get_taiwan_island_index_history"]() == "目前沒有寶島股價指數歷史資料。"


def test_broker_shows_the_address_of_the_business_it_has():
    row = {"出表日期": "1151231", "證券代號": "2200", "券商(證券IB)簡稱": "元大期貨", "業務種類": "自營", "負責人": "甲", "總經理": "乙",
           "實收資本額（仟元）": "3000", "開業日期": "990702", "電話": "02-27176000", "營業處所－經": "", "營業處所－自": "台北市", "營業處所－承": ""}
    assert _reply(broker, "/opendata/t187ap18", [row], "get_broker_basic_info") == (
        "共有 1 筆證券商基本資料（出表日期 1151231）：\n\n"
        "- 元大期貨 (2200): 自營 | 負責人 甲 | 總經理 乙 | 實收資本額 3000 仟元 | 開業 990702 | 電話 02-27176000 | 地址 台北市\n")
