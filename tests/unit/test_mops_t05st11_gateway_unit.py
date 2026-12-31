"""sources/mops/t05st11.py 的單元測試：背書保證與資金貸放頁（不打網路）。

版面取自 2330 民國115年11月的真實頁面（2026-12-31 讀取），只留表頭與本公司、各子公司列。
"""

import pytest

from sources.mops.t05st11 import lending_and_guarantees
from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools.mops import treasury_guarantees
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline


def _table(*rows):
    return "<table class='hasBorder'>" + "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows) + "</table>"


LENDING = _table(["是否有資金貸放餘額", "本月", "上月", "最高限額"], ["本公司 無 資金貸放餘額", "0", "0", "1,132,435,322"],
                 ["各子公司 有 資金貸放餘額", "285,010,150", "273,840,000", "1,132,435,322"])
GUARANTEES = _table(["是否有背書保證資訊", "本月增減金額", "至本月份累計餘額", "最高額度"],
                    ["本公司 有 背書保證資訊", "-1,000", "235,404,400", "2,264,870,644"])
PAGE = ("<html><table></table>" + _table(["本資料由 (上市公司) 台積電 公司提供"]) + _table(["民國115年11月", "單位：新台幣仟元"])
        + LENDING + GUARANTEES + "</html>")


def _client(html, seen=None):
    def route(_params, form):
        if seen is not None:
            seen.append((form["co_id"], form["isnew"], form["year"], form["month"]))
        return html.encode("utf-8")

    return OfflineClient({"/ajax_t05st11": route})


def test_tables_are_returned_as_published_without_the_empty_one():
    tables = lending_and_guarantees(_client(PAGE), "2330")
    assert [len(t) for t in tables] == [1, 1, 3, 2]
    assert tables[2][2] == ["各子公司 有 資金貸放餘額", "285,010,150", "273,840,000", "1,132,435,322"]


def test_request_is_the_latest_month_or_a_zero_padded_one():
    seen = []
    lending_and_guarantees(_client(PAGE, seen), "2330")
    lending_and_guarantees(_client(PAGE, seen), "2330", (114, 6))
    assert seen == [("2330", "true", "", ""), ("2330", "false", "114", "06")]


def test_no_filing_and_unknown_company_are_no_data():
    assert lending_and_guarantees(_client(f"<html>{_table(['查無資料'])}</html>"), "2330", (90, 1)) is None
    assert lending_and_guarantees(_client("<html><font color='red'>9999 之公司不存在！</font></html>"), "9999") is None


@pytest.mark.parametrize("html", [
    "<html>FOR SECURITY REASONS</html>", "<html>系統維護中</html>", PAGE.replace(GUARANTEES, ""),
    PAGE.replace("是否有資金貸放餘額", "資金貸放"),
])
def test_a_page_without_the_two_tables_is_a_format_error(html):
    with pytest.raises(UpstreamFormatError, match="非預期頁面"):
        lending_and_guarantees(_client(html), "2330")


def test_tool_prints_every_table():
    fn = register_module_tools(treasury_guarantees, _client(PAGE))["get_company_lending_and_guarantees"]
    text = fn("2330")
    assert "台積電" in text and "民國115年11月" in text and "285,010,150" in text and "235,404,400" in text
