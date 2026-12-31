"""utils/mops.py 與 tools/mops/ 的單元測試（不打網路）。

MOPS 的欄位結構由 tests/contract/test_mops_api.py 驗證；這裡只測我們自己的邏輯：
回應碼判讀、表頭攤平、HTML 表格解析、月份/年度參數處理、依欄名查找欄位。
"""

from datetime import datetime

import pytest
from fastmcp.exceptions import ToolError

from sources.markup import parse_html_table, parse_html_tables
from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tests.unit.test_mops_dividends_gateway_unit import common_row, preferred_row
from tests.unit.test_mops_dividends_gateway_unit import reply as dividend_reply
from tests.unit.test_mops_investor_conference_gateway_unit import header as conference_header
from tools.mops import dividend, financial_statements, investor_conference, monthly_revenue, treasury_guarantees
from utils.errors import InvalidArgument
from utils.mops import (
    MopsQueryError,
    flatten_titles,
    leaf_titles,
    mops_legacy_post,
    mops_post,
    report_month,
    to_roc_year,
)

pytestmark = pytest.mark.offline

NESTED_TITLES = [
    {"main": "會計項目", "sub": []},
    {"main": "114年第2季", "sub": [{"main": "金額", "sub": []}, {"main": "%", "sub": []}]},
]


def _ok(result):
    return {"code": 200, "message": "查詢成功", "result": result}


# ---------- utils.mops ----------

def test_flatten_titles_prefixes_group_names():
    assert flatten_titles(NESTED_TITLES) == ["會計項目", "114年第2季 金額", "114年第2季 %"]


def test_leaf_titles_drops_group_names():
    assert leaf_titles(NESTED_TITLES) == ["會計項目", "金額", "%"]


@pytest.mark.parametrize("year,expected", [("2025", 114), ("114", 114), (" 2026 ", 115), ("99", 99)])
def test_to_roc_year_accepts_both_calendars(year, expected):
    assert to_roc_year(year) == expected


@pytest.mark.parametrize("year", ["今年", "2025Q1", "", "0", "1911", "9999", "-5"])
def test_to_roc_year_rejects_what_is_not_a_year_in_chinese(year):
    with pytest.raises(InvalidArgument, match="年度必須是西元（例如 2025）或民國（例如 114）"):
        to_roc_year(year)


def test_report_month_takes_both_or_neither():
    assert report_month("", "") is None
    assert report_month("2026", "09") == report_month("115", "9") == (115, 9)
    for year, month in (("2026", ""), ("", "9")):
        with pytest.raises(InvalidArgument, match="請同時指定 year 與 month"):
            report_month(year, month)
    for month in ("13", "0", "一月"):
        with pytest.raises(InvalidArgument, match="month 必須是 1～12"):
            report_month("2026", month)


def test_mops_post_returns_result_on_200():
    client = OfflineClient({"/mops/api/t164sb04": _ok({"x": 1})})
    assert mops_post(client, "t164sb04", {}) == {"x": 1}


def test_mops_post_treats_406_as_no_data():
    client = OfflineClient({"/mops/api/t164sb04": {"code": 406, "message": "查無相符資料", "result": None}})
    assert mops_post(client, "t164sb04", {}) is None


def test_mops_post_raises_on_other_codes():
    """參數錯誤不能被當成「查無資料」，否則使用者會以為該公司真的沒有財報."""
    client = OfflineClient({"/mops/api/t164sb04": {"code": 500, "message": "公司代號格式錯誤", "result": None}})
    with pytest.raises(MopsQueryError, match="公司代號格式錯誤"):
        mops_post(client, "t164sb04", {})


def test_parse_html_table_targets_table_by_id_and_cleans_text():
    html = """
    <table id='other'><tr><td>ignore</td></tr></table>
    <table id='myTable'>
      <tr><th>代號</th><th>內容</th></tr>
      <tr><td>2330</td><td>第一行<br>第二行 &amp; 更多</td></tr>
      <tr><td>2317</td><td><table><tr><td>巢狀</td></tr></table></td></tr>
    </table>
    <table id='after'><tr><td>ignore</td></tr></table>
    """
    rows = parse_html_table(html, "myTable")
    assert rows[0] == ["代號", "內容"]
    assert rows[1] == ["2330", "第一行 第二行 & 更多"]
    assert rows[2] == ["2317", "巢狀"]  # 巢狀表格併入外層儲存格文字，不另起一列
    assert len(rows) == 3


# ---------- financial statements ----------

def test_statement_tool_sends_roc_year_and_needs_both_year_and_season():
    seen = {}

    def route(_params, body):
        seen.update(body)
        return _ok({"titles": NESTED_TITLES, "reportList": [["營業收入合計", "1", "100.00"]]})

    tools = register_module_tools(financial_statements, OfflineClient({"/mops/api/t164sb05": route}))
    fn = tools["get_company_cash_flow_statement"]
    assert "營業收入合計" in fn("2330", "2025", 4)
    assert (seen["year"], seen["season"], seen["dataType"]) == ("114", "4", "2")
    with pytest.raises(ToolError, match="請同時指定 year 與 season"):
        fn("2330", "", 4)
    with pytest.raises(ToolError, match="請同時指定 year 與 season"):
        fn("2330", "2025")


def test_statement_tool_defaults_to_latest_quarter():
    """不帶年季 → dataType=1 並帶空的 year/season（少了這兩欄 MOPS 會回參數異常）."""
    seen = {}

    def route(_params, body):
        seen.update(body)
        return _ok({"titles": NESTED_TITLES, "reportList": [["營業收入合計", "1", "100.00"]]})

    tools = register_module_tools(financial_statements, OfflineClient({"/mops/api/t164sb04": route}))
    assert "營業收入合計" in tools["get_company_income_statement"]("2330")
    assert seen == {"companyId": "2330", "dataType": "1", "year": "", "season": "", "subsidiaryCompanyId": ""}


def test_statement_tool_reports_unpublished_quarter():
    client = OfflineClient({"/mops/api/t164sb04": {"code": 406, "message": "查無相符資料", "result": None}})
    tools = register_module_tools(financial_statements, client)
    assert "查無 2330 在116 年第 1 季" in tools["get_company_income_statement"]("2330", "2027", 1)


# ---------- monthly revenue ----------

REVENUE_BY_MONTH = {"7": "80", "8": "100"}
REVENUE_TITLES = [{"sub": [], "main": "項目"}, {"sub": [], "main": "營業收入淨額"}]


def _revenue_route(seen=None):
    def route(_params, body):
        if seen is not None:
            seen.append(dict(body))
        month = body["month"] or "8"  # dataType=1（最新）時 month 為空，回 8 月
        if month not in REVENUE_BY_MONTH:
            return {"code": 406, "message": "查無相符資料", "result": None}
        return _ok({"companyAbbreviation": "台積電", "yymm": f"1150{month}", "titles": REVENUE_TITLES,
                    "data": [["本月", REVENUE_BY_MONTH[month]], ["增減百分比", "5.0"]]})
    return route


def test_revenue_range_adds_mom_and_marks_unpublished_months():
    tools = register_module_tools(monthly_revenue, OfflineClient({"/mops/api/t05st10_ifrs": _revenue_route()}))
    text = tools["get_company_monthly_revenue"]("2330", "202608", "202609")
    assert "2026-08 | 本月:100 | 月增率:25.00 | 增減百分比:5.0" in text  # 多抓的 7 月只用來算月增率
    assert "2026-07" not in text
    assert "2026-09: 尚未公告或查無資料" in text
    assert text.startswith("【台積電(2330)")


def test_revenue_defaults_to_latest_month_with_prior_month():
    seen = []
    tools = register_module_tools(monthly_revenue, OfflineClient({"/mops/api/t05st10_ifrs": _revenue_route(seen)}))
    text = tools["get_company_monthly_revenue"]("2330")
    assert seen[0] == {"companyId": "2330", "dataType": "1", "year": "", "month": "", "subsidiaryCompanyId": ""}
    assert (seen[1]["year"], seen[1]["month"]) == ("115", "7")
    assert "2026-07 | 本月:80" in text and "2026-08 | 本月:100 | 月增率:25.00" in text


# ---------- dividend history ----------

def test_dividend_tool_validates_arguments_and_maps_year_type(monkeypatch):
    monkeypatch.setattr("utils.date_helper.taipei_today", lambda: datetime(2027, 1, 1))
    seen = {}

    def route(_params, body):
        seen.update(body)
        return _ok(dividend_reply(common=[common_row("114年年度", "6.0")], preferred=[preferred_row("2330A 某特", "2.5")]))

    tools = register_module_tools(dividend, OfflineClient({"/mops/api/t05st09_2": route}))
    fn = tools["get_company_dividend"]
    text = fn("2330", "2023", "2025", year_type="board")
    assert text.startswith("【台積電(2330) 股利分派歷史 民國112～114年（依董事會決議年度）】")
    common, preferred = text.index("〔普通股〕\n決議（擬議）進度:股東會確認 | "), text.index("〔特別股〕\n2330A 某特 | 決議")
    assert common < text.index("盈餘分配之現金股利（元/股）:6.0") < preferred < text.index("盈餘分配之現金股利（元/股）:2.5")
    assert (seen["firstYear"], seen["lastYear"], seen["queryType"]) == ("112", "114", "1")
    fn("2330")
    assert (seen["firstYear"], seen["lastYear"]) == ("115", "116")
    fn("2330", end_year="2015")
    assert (seen["firstYear"], seen["lastYear"]) == ("103", "104")
    with pytest.raises(ToolError, match="不可晚於"):
        fn("2330", "2025", "2023")
    with pytest.raises(ToolError, match="最多 10 年"):
        fn("2330", "2010", "2025")


def test_dividend_tool_without_distributions():
    client = OfflineClient({"/mops/api/t05st09_2": _ok(dividend_reply())})
    assert "查無 6488 在民國 100～102 年的股利分派資料" in register_module_tools(dividend, client)["get_company_dividend"](
        "6488", "100", "102")


# ---------- investor conferences ----------

CONF_HTML = "<table id='myTable'>" + conference_header() + "<tr>{late}</tr><tr>{early}</tr></table>"


def _conf_row(code, day):
    cells = [code, "名稱", day, "14:00", "地點", "摘要", "zh.pdf", "en.pdf", "https://x", "", "無。", ""]
    return "".join(f"<td>{c}</td>" for c in cells)


def test_conference_month_is_zero_padded_and_rows_sorted_by_date():
    seen = {}

    def route(_params, body):
        seen.update(body)
        html = CONF_HTML.format(late=_conf_row("1101", "115/09/30"), early=_conf_row("2330", "115/09/01"))
        return html.encode("utf-8")

    tools = register_module_tools(investor_conference, OfflineClient({"/mops/web/ajax_t100sb02_1": route}))
    text = tools["get_investor_conferences"]("2026", "9")
    assert seen["month"] == "09" and seen["year"] == "115" and seen["step"] == "1"
    assert text.index("115/09/01") < text.index("115/09/30")


def test_conference_argument_validation():
    tools = register_module_tools(investor_conference, OfflineClient({}))
    fn = tools["get_investor_conferences"]
    with pytest.raises(ToolError, match="month 必須是"):
        fn("2026", "13")


def test_conference_unexpected_page_is_an_error_not_no_data():
    """防爬封鎖頁或改版頁既無資料表也無「查無資料」，要回報錯誤而非「查無法說會」."""
    pages = {"blocked": b"<html>FOR SECURITY REASONS, THIS PAGE CAN NOT BE ACCESSED!</html>",
             "empty": "<html><center>查無資料</center></html>".encode("utf-8")}
    fn = register_module_tools(investor_conference, OfflineClient({"/mops/web/ajax_t100sb02_1": lambda _p, b: pages[b["co_id"]]}))[
        "get_investor_conferences"]
    with pytest.raises(ToolError, match="^查詢失敗"):
        fn("2026", code="blocked")
    assert "查無" in fn("2026", code="empty")


# ---------- parse_html_tables ----------

def test_parse_html_tables_splits_unclosed_tables():
    """t35sc09 每數百列就開新 <table> 卻沒關上一張；不能把第二張當成巢狀而吞掉整張資料表."""
    html = ("<table><tr><td>標題</td></tr></table>"
            "<table class='hasBorder'><tr><td>1</td><td>6655</td></tr>"
            "<table class='hasBorder'><tr><td>2</td><td>1437</td></tr></table>"
            "<table><tr><td>合計<table><tr><td>巢狀</td></tr></table></td></tr></table>")
    tables = parse_html_tables(html)
    assert tables == [[["標題"]], [["1", "6655"]], [["2", "1437"]], [["合計巢狀"]]]


# ---------- major news: test_mops_major_news_gateway_unit.py ----------
# ---------- insiders: test_mops_insiders_gateway_unit.py ----------
# ---------- lending (buybacks: test_mops_t35sc09_gateway_unit.py) ----------

def test_lending_page_without_tables_is_an_error_unless_it_says_no_data():
    blocked = b"<html>FOR SECURITY REASONS</html>"
    empty = "<html><table><tr><td>查無資料</td></tr></table></html>".encode("utf-8")
    unknown = "<html><center><font color='red'>9999 之公司不存在！</font></center></html>".encode("utf-8")
    pages = {"1": blocked, "2": empty, "9999": unknown}
    fn = register_module_tools(treasury_guarantees, OfflineClient({"/ajax_t05st11": lambda _p, b: pages[b["co_id"]]}))[
        "get_company_lending_and_guarantees"]
    with pytest.raises(ToolError, match="^查詢失敗"):
        fn("1")
    assert "查無 2" in fn("2") and "查無 9999" in fn("9999")
    with pytest.raises(ToolError, match="同時指定"):
        fn("2", year="2026")


# ---------- caching: only answers ----------

def _caching_client(suffix, replies):
    """An OfflineClient with the cache on, answering with ``replies`` in turn; the list of requests it got."""
    asked = []

    def route(_params, body):
        asked.append(body)
        return replies[min(len(asked), len(replies)) - 1]

    client = OfflineClient({suffix: route})
    client.cache_ttl = 60
    return client, asked


@pytest.mark.parametrize("answer, value", [(_ok({"rows": 1}), {"rows": 1}), ({"code": 406, "message": "查無資料"}, None)])
def test_mops_failure_is_asked_again_and_an_answer_is_kept(answer, value):
    client, asked = _caching_client("/mops/api/x", [{"code": 500, "message": "系統忙碌"}, answer])
    with pytest.raises(MopsQueryError):
        mops_post(client, "x", {"companyId": "2330"})
    assert [mops_post(client, "x", {"companyId": "2330"}) for _ in range(3)] == [value] * 3
    assert len(asked) == 2, "失敗的回應不可留在快取，成功的只取一次"


def test_legacy_page_is_kept_only_when_it_is_the_page():
    maintenance = "<html>系統維護中</html>".encode("utf-8")
    page = "<table><tr><th>買回價格區間</th></tr></table>".encode("utf-8")
    client, asked = _caching_client("/ajax_x", [maintenance, page])
    pages = [mops_legacy_post(client, "ajax_x", {"co_id": "1"}, known_by=("查無資料", "買回價格區間")) for _ in range(3)]
    assert "維護中" in pages[0] and "買回價格區間" in pages[1] == pages[2] and len(asked) == 2
