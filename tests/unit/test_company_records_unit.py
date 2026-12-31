"""依代號查詢的工具要列出該代號的每一列，不是只有第一列（不打網路）。

同一家公司在這些 OpenAPI 清單裡可能有多列（一列一項規章、一位大股東、一筆申報、一場股東會）；
曾經只取第一列，回覆看起來正常，其餘資料卻默默消失。
"""

import logging

import pytest
import requests
from fastmcp.exceptions import ToolError

from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools.company import basic_info
from tools.trading import dividend_schedule
from utils.api_client import TWSEAPIClient

pytestmark = pytest.mark.offline

SHAREHOLDERS = [
    {"公司代號": "7818", "公司名稱": "甲", "大股東名稱": "股東一"},
    {"公司代號": "2330", "公司名稱": "台積電", "大股東名稱": "唯一股東"},
    {"公司代號": "7818", "公司名稱": "甲", "大股東名稱": "股東二"},
]


def _major_shareholders(code):
    client = OfflineClient({"/opendata/t187ap02_L": SHAREHOLDERS})
    return register_module_tools(basic_info, client)["get_company_major_shareholders"](code)


def test_every_row_of_the_company_is_shown():
    text = _major_shareholders("7818")
    assert text.startswith("公司代號 7818 共有 2 筆資料：\n\n")
    assert "股東一" in text and "股東二" in text and "唯一股東" not in text


def test_a_single_row_is_shown_without_a_count():
    assert _major_shareholders("2330") == "公司代號: 2330\n公司名稱: 台積電\n大股東名稱: 唯一股東"


def test_a_company_without_rows_says_so():
    assert _major_shareholders("9999") == "查無公司代號 9999 的資料"


def test_both_shareholder_meetings_are_shown():
    rows = [{"公司代號": "1101", "公司名稱": "台泥", "股東常(臨時)會": "臨時會", "出表日期": "1151231"},
            {"公司代號": "1101", "公司名稱": "台泥", "股東常(臨時)會": "常會", "出表日期": "1151231"}]
    tool = register_module_tools(basic_info, OfflineClient({"/opendata/t187ap38_L": rows}))[
        "get_company_shareholder_meeting_announcements_by_code"]
    text = tool("1101")
    assert text.startswith("台泥 (1101) 股東會公告資訊（共 2 場）：")
    assert text.index("臨時會\n") < text.index("常會", text.index("臨時會\n") + 4) and "出表日期" not in text
    assert "查無" in tool("9999")


def test_every_dividend_row_of_the_code_is_shown():
    rows = [{"Code": "2330", "Date": "1160312"}, {"Code": "2330", "Date": "1160611"}]
    tool = register_module_tools(dividend_schedule, OfflineClient({"/exchangeReport/TWT48U_ALL": rows}))["get_dividend_rights_schedule"]
    assert "代號 2330 共有 2 筆除權除息預告" in tool("2330") and "1160611" in tool("2330")


def test_a_failure_is_logged_once_with_its_arguments_and_url(monkeypatch, caplog):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests.Session, "request", refuse)
    tool = register_module_tools(basic_info, TWSEAPIClient(request_interval=0, cache_ttl=0))["get_company_profile"]
    with caplog.at_level(logging.ERROR), pytest.raises(ToolError, match="^查詢失敗: 來源網站目前無法連線（連線失敗（ConnectionError）），請稍後再試（不代表沒有資料）$"):
        tool(code="2330")
    assert [r.getMessage() for r in caplog.records] == ["Error in get_company_profile(code='2330'): refused"]
    assert "while fetching https://openapi.twse.com.tw/v1/opendata/t187ap03_L" in caplog.text


@pytest.mark.parametrize("endpoint, tool", [
    ("/opendata/t187ap22_L", "get_company_sec_regulatory_penalties"),
    ("/opendata/t187ap23_L", "get_company_information_disclosure_violations"),
])
def test_lists_that_call_the_code_by_another_name(endpoint, tool):
    """這兩份清單的代號欄是「股票代號」；只認「公司代號」時，不管查哪家公司都回查無."""
    rows = [{"發函日期": "1151201", "股票代號": "1101", "公司名稱": "台泥", "違規事由": "甲"},
            {"發函日期": "1151215", "股票代號": "1101", "公司名稱": "台泥", "違規事由": "乙"}]
    fn = register_module_tools(basic_info, OfflineClient({endpoint: rows}))[tool]
    assert "共有 2 筆" in fn("1101") and "違規事由: 乙" in fn("1101") and fn("2330").startswith("查無公司代號 2330")


def test_a_list_without_a_code_column_is_an_error_not_no_data():
    client = OfflineClient({"/opendata/t187ap02_L": [{"證券代碼": "2330", "大股東名稱": "甲"}]})
    with pytest.raises(ToolError, match="找不到代號欄位"):
        register_module_tools(basic_info, client)["get_company_major_shareholders"]("2330")
