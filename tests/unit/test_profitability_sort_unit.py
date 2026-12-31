"""get_company_profitability_analysis_summary 排序參數的單元測試（不打網路）。

docstring 列給呼叫端的是短欄名（毛利率(%)），程式卻只認 t187ap17_L 的完整欄名，
不符時默默改依公司代號排序——呼叫端拿到的排行完全不是它要的。
"""

import pytest
from fastmcp.exceptions import ToolError

from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools.company import financials

pytestmark = pytest.mark.offline

GROSS = "毛利率(%)(營業毛利)/(營業收入)"
NET = "稅後純益率(%)(稅後純益)/(營業收入)"

ROWS = [
    {"公司代號": "1101", "公司名稱": "台泥", "年度": "115", "季別": "2", GROSS: "10.0", NET: "30.0"},
    {"公司代號": "2330", "公司名稱": "台積電", "年度": "115", "季別": "2", GROSS: "59.0", NET: "20.0"},
    {"公司代號": "2002", "公司名稱": "中鋼", "年度": "115", "季別": "2", GROSS: "5.0", NET: "1.0"},
]


@pytest.fixture
def tool():
    tools = register_module_tools(financials, OfflineClient({"/opendata/t187ap17_L": ROWS}))
    return tools["get_company_profitability_analysis_summary"]


def _codes(text: str) -> list:
    return [line.split()[1] for line in text.splitlines() if line.startswith("- ")]


@pytest.mark.parametrize("order_by", ["毛利率(%)", GROSS])
def test_documented_short_name_and_full_column_both_sort_by_that_column(tool, order_by):
    assert _codes(tool(order_by=order_by)) == ["2330", "1101", "2002"]


def test_default_is_net_margin_descending(tool):
    assert _codes(tool()) == ["1101", "2330", "2002"]


def test_limit_and_offset_page_through_the_sorted_rows(tool):
    """改用 limit/offset 前是 page_size/page_number，而且超過 100 會被默默截成 100."""
    text = tool(limit=1, offset=1)
    assert _codes(text) == ["2330"]
    assert "顯示第 2–2 筆" in text and "... 還有 1 筆，使用 offset=2 查看更多" in text
    assert "offset=5 已超出範圍" in tool(offset=5)


def test_companies_without_a_figure_go_last_in_both_directions():
    """每季約 5 家沒有純益率；遞增時空值不可排在第一名."""
    rows = [{**ROWS[0], "公司代號": code, NET: value}
            for code, value in (("A", "3.0"), ("B", ""), ("C", "-1,200.50"), ("D", "N/A"), ("E", "900.0"))]
    fn = register_module_tools(financials, OfflineClient({"/opendata/t187ap17_L": rows}))[
        "get_company_profitability_analysis_summary"]
    assert _codes(fn(order_direction="asc")) == ["C", "A", "E", "B", "D"]
    assert _codes(fn(order_direction="desc")) == ["E", "A", "C", "B", "D"]


@pytest.mark.parametrize("args, message", [
    ({"limit": 0}, "limit 必須介於 1 以上（收到 0）"),
    ({"offset": -1}, "offset 不可為負數（收到 -1）"),
])
def test_bad_paging_arguments_are_errors_not_clamped(tool, args, message):
    with pytest.raises(ToolError) as err:
        tool(**args)
    assert str(err.value) == message
