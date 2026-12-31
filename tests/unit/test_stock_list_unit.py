"""清單工具共用零件的單元測試（不打網路）：依代號／名稱篩選的個股清單、標題列清單、OpenAPI 清單的前置整理、
四捨五入後的數字。
"""

from dataclasses import dataclass

import pytest

from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from toolkit import format_stock_list, select_stocks, with_values
from tools.company import basic_info
from tools.trading import market
from utils import fixed, format_titled_list

pytestmark = pytest.mark.offline


@dataclass(frozen=True)
class Row:
    code: str
    name: str


ROWS = [Row("2330", "台積電"), Row("2303", "聯電"), Row("0050", "元大台灣50")]


# ---------- 個股清單 ----------

@pytest.mark.parametrize("stock_no, name, codes", [
    ("", "", ["2330", "2303", "0050"]),
    ("2303", "", ["2303"]),
    ("", "電", ["2330", "2303"]),
    ("2303", "台積", []),
])
def test_select_stocks(stock_no, name, codes):
    assert [r.code for r in select_stocks(ROWS, stock_no, name)] == codes


def _list(rows=ROWS, stock_no="", name="", limit=50, offset=0, **kwargs):
    return format_stock_list(rows, "標題", lambda r: f"{r.code} {r.name}", limit, offset, stock_no=stock_no, name=name,
                             data_type="20250103 的收盤行情", **kwargs)


def test_stock_list_says_which_argument_matched_nothing():
    assert _list(rows=[]) == "查無 20250103 的收盤行情"
    assert _list(rows=[], stock_no="2330") == "查無 20250103 的收盤行情"
    assert _list(stock_no="9999", name="電") == "查無股票代號 9999 在 20250103 的收盤行情"
    assert _list(stock_no="2330", name="聯電") == "查無名稱包含「聯電」的股票在 20250103 的收盤行情"


def test_stock_list_page_note_and_preface():
    assert _list(limit=2, note="單位：張", preface="欄位: 代號 名稱\n") == (
        "【標題】（共 3 筆，單位：張，顯示第 1–2 筆）\n\n欄位: 代號 名稱\n\n2330 台積電\n2303 聯電\n\n"
        "... 還有 1 筆，使用 offset=2 查看更多")
    assert _list(offset=3) == "offset=3 已超出範圍，20250103 的收盤行情共 3 筆。"


def test_titled_list_in_another_unit():
    text = format_titled_list(ROWS, "重大訊息", lambda r: r.code, 1, 1, unit="則")
    assert text == "【重大訊息】（共 3 則，顯示第 2–2 則）\n\n2303\n\n... 還有 1 則，使用 offset=2 查看更多"


# ---------- OpenAPI 清單的前置整理 ----------

def test_with_values_keeps_rows_that_say_something():
    rows = [{"a": "", "b": "N/A"}, {"a": "", "b": "5"}, {"a": "x"}]
    assert with_values("a", "b")(rows) == rows[1:]


def _company_tool(endpoint, rows, name):
    return register_module_tools(basic_info, OfflineClient({endpoint: rows}))[name]


def test_board_shortage_lists_only_companies_with_a_shortage():
    fn = _company_tool("/opendata/t187ap08_L", [
        {"公司代號": "1101", "公司名稱": "台泥", "全體董事不足股數": "0", "全體監察人不足股數": ""},
        {"公司代號": "1102", "公司名稱": "亞泥", "全體董事不足股數": "1,000", "全體監察人不足股數": "0"},
        {"公司代號": "1103", "公司名稱": "嘉泥", "全體董事不足股數": "5", "全體監察人不足股數": "6"},
    ], "get_company_board_insufficient_shares")
    text = fn()
    assert text.startswith("共有 2 筆董監事持股不足法定成數資料：") and "台泥" not in text
    assert "- 亞泥 (1102): 董事不足 1,000 股\n" in text and "- 嘉泥 (1103): 董事不足 5 股, 監察人不足 6 股\n" in text


def test_independent_directors_feed_is_one_row_per_director_but_the_reply_one_per_company():
    fn = _company_tool("/opendata/t187ap30_L", [
        {"公司代號": code, "公司名稱": name} for code, name in (("2330", "台積電"), ("1101", "台泥"), ("2330", "台積電"), ("", ""))
    ], "get_companies_with_independent_directors")
    text = fn()
    assert text.startswith("共有 2 筆") and text.index("1101") < text.index("2330") and text.count("2330") == 1


def test_source_without_any_consecutive_shortage_is_said_plainly():
    """以前只回一行標題，看不出是沒有公司，還是沒查到."""
    fn = _company_tool("/opendata/t187ap10_L", [{"連續不足達3個月": " ", "連續不足逾1年以上": ""}],
                       "get_company_board_insufficient_shares_consecutive")
    assert fn() == "目前沒有董監事持股不足法定成數連續達 3 個月以上的公司資料。"


def test_after_hours_trading_of_a_stock_that_did_not_trade():
    rows = [{"Code": "2330", "Name": "台積電", "TradePrice": "1000", "TradeVolume": "", "BidVolume": "5", "AskVolume": ""}]
    fn = register_module_tools(market, OfflineClient({"/exchangeReport/BFT41U": rows}))["get_after_hours_trading"]
    assert fn(code="2330") == "台積電 (2330) 盤後定價交易資訊：\n\n成交價: 1000\n狀態: 無成交\n委買量: 5"
    assert fn(code="2317") == "查無股票代碼 2317 的盤後定價交易資料。"
    assert fn() == "目前沒有盤後定價交易成交資料。"


# ---------- 四捨五入後的數字 ----------

def test_fixed():
    assert (fixed(1234.567), fixed(None), fixed(3.2, suffix="%"), fixed(None, suffix="%")) == ("1,234.57", "-", "3.20%", "-")
    assert (fixed(0.5, signed=True), fixed(-1200, 0, signed=True)) == ("+0.50", "-1,200")
