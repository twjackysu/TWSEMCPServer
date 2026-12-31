"""utils/date_helper.py 的西元 → 上游格式轉換（不打網路）。

工具一律收西元 YYYYMMDD（toolkit.TradingDate），送給上游前用這些函式轉成對方要的格式；每種格式都必須與
原本各工具自己寫的轉換逐字相同，否則送出的請求就變了。
"""

from datetime import date

import pytest

from utils.date_helper import (
    check_order,
    month_bounds,
    month_span,
    parse_roc_date,
    roc_date,
    roc_day,
    roc_long,
    roc_slash,
    roc_year_of,
    slash_date,
)
from utils.errors import InvalidArgument

pytestmark = pytest.mark.offline


@pytest.mark.parametrize("ymd,slashed,compact,year", [
    ("20260930", "115/09/30", "1150930", 115),
    ("20120502", "101/05/02", "1010502", 101),
    ("20101231", "99/12/31", "0991231", 99),  # 民國 100 年以前：緊湊格式補到 3 碼，斜線格式不補（與 MOPS 一致）
])
def test_roc_forms(ymd, slashed, compact, year):
    assert roc_date(ymd) == slashed
    assert roc_date(ymd, sep="") == compact
    assert roc_year_of(ymd) == year


def test_slash_date_for_tpex():
    assert slash_date("20260930") == "2026/09/30"


def test_roc_day_as_twse_monthly_reports_print_it():
    """FMTQIK / MI_5MINS_HIST 印的日期：民國 100 年以前前面補一個空白."""
    assert roc_day(date(2005, 1, 3)) == " 94/01/03"
    assert roc_day(date(2025, 1, 2)) == "114/01/02"


@pytest.mark.parametrize("ymd,bounds", [
    ("20240210", ("20240201", "20240229")), ("20250228", ("20250201", "20250228")), ("20261231", ("20261201", "20261231")),
])
def test_month_bounds(ymd, bounds):
    assert month_bounds(ymd) == bounds


def test_month_span_crosses_the_year_and_defaults_to_one_month():
    assert month_span("202511", "202602", 12) == [(2025, 11), (2025, 12), (2026, 1), (2026, 2)]
    assert month_span("202512", "", 12) == month_span("", "202512", 12) == [(2025, 12)]
    assert len(month_span("202501", "202512", 12)) == 12


@pytest.mark.parametrize("start,end,message", [
    ("2026-01", "202602", "格式錯誤"),
    ("202613", "202613", "格式錯誤"),
    ("20261", "", "格式錯誤"),
    ("202603", "202601", "不可晚於"),
    ("202501", "202601", "最多 12 個月（目前 13 個月）"),
])
def test_month_span_rejections(start, end, message):
    with pytest.raises(InvalidArgument, match=message):
        month_span(start, end, 12)


@pytest.mark.parametrize("text", ["115/09/01", " 115/09/01 ", "115年09月01日", "1150901"])
def test_every_printed_form_of_a_roc_date_is_read(text):
    assert parse_roc_date(text) == date(2026, 9, 1)


@pytest.mark.parametrize("text, day", [("94/01/03", date(2005, 1, 3)), ("0890310", date(2000, 3, 10)), ("990202", date(2010, 2, 2))])
def test_roc_years_before_100(text, day):
    assert parse_roc_date(text) == day


@pytest.mark.parametrize("text", ["", "--", "115/02/30", "115/09", "115/09/01/02", "20260901", "2026/09/01", "901", "合計"])
def test_anything_else_is_not_a_date(text):
    assert parse_roc_date(text) is None


@pytest.mark.parametrize("day, slashed, long", [
    (date(2005, 1, 3), "94/01/03", "94年01月03日"), (date(2026, 9, 1), "115/09/01", "115年09月01日"),
])
def test_days_as_the_sources_print_them(day, slashed, long):
    assert (roc_slash(day), roc_long(day)) == (slashed, long)
    assert parse_roc_date(slashed) == parse_roc_date(long) == day


def test_a_range_must_not_end_before_it_starts():
    check_order("20260901", "20260901")
    with pytest.raises(InvalidArgument, match="起始日期 20260902 不可晚於結束日期 20260901"):
        check_order("20260902", "20260901")
