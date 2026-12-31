"""tools/history/market_breadth.py 與 sources/twse/mi_5mins.py（不打網路）；資料列取自證交所 2026-12-31 的回應。"""

import pytest

from sources.twse.mi_5mins import FIELDS, RunningTotals, order_statistics
from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools.history import market_breadth
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline

ROWS = [["09:00:00", "383,894", "5,496,788", "300,783", "1,197,338", "0", "0", "0"],
        ["13:29:55", "22,185,610", "23,326,263", "26,590,845", "13,314,258", "1,935,606", "7,367,918", "479,359"],
        ["13:30:00", "22,193,241", "23,450,572", "26,598,116", "13,443,541", "2,014,899", "7,921,614", "535,659"]]
NO_DATA = {"stat": "很抱歉，沒有符合條件的資料!"}


def _reply(rows=None, fields=FIELDS, date="20261231"):
    return {"stat": "OK", "date": date, "fields": list(fields), "data": ROWS if rows is None else rows}


def _tools(path, payload):
    return register_module_tools(market_breadth, OfflineClient({path: payload}))


def test_rows_become_running_totals():
    day = order_statistics(OfflineClient({"/MI_5MINS": _reply()}))
    assert day.date == "20261231" and len(day.rows) == 3
    assert day.rows[-1] == RunningTotals("13:30:00", 22193241, 23450572, 26598116, 13443541, 2014899, 7921614, 535659)


def test_a_renamed_column_is_an_error_and_a_holiday_is_none():
    with pytest.raises(UpstreamFormatError, match="累積成交金額"):
        order_statistics(OfflineClient({"/MI_5MINS": _reply(fields=[*FIELDS[:-1], "成交金額"])}))
    assert order_statistics(OfflineClient({"/MI_5MINS": NO_DATA}), "20261227") is None


def test_the_order_statistics_say_which_day_they_are_and_end_with_the_close():
    """以前叫「即時交易統計」，回的卻是前一交易日，也沒有日期."""
    fn = _tools("/MI_5MINS", _reply())["get_market_order_statistics"]
    text = fn(limit=2)
    assert text.startswith("【20261231 每 5 秒委託成交統計】（累計值，共 3 筆，顯示最後 2 筆）") and "09:00:00" not in text
    assert text.endswith("13:30:00 | 委買 22,193,241 筆 23,450,572 張 | 委賣 26,598,116 筆 13,443,541 張 | "
                         "成交 2,014,899 筆 7,921,614 張 535,659 百萬元")
    assert _tools("/MI_5MINS", NO_DATA)["get_market_order_statistics"]("20261227").startswith("查無 20261227")


def test_breadth_shows_both_scopes_and_the_day():
    rows = [["上漲(漲停)", "5,948(54)", "554(24)"], ["下跌(跌停)", "4,843(232)", "412(0)"], ["持平", "1,046", "96"],
            ["未成交", "27,206", "15"], ["無比價", "3,432", "14"]]
    reply = {"stat": "OK", "date": "20261231", "tables": [
        {"title": "漲跌證券數合計", "fields": ["類型", "整體市場", "股票"], "data": rows}]}
    assert _tools("/MI_INDEX", reply)["get_market_gain_loss_statistics"]() == (
        "【20261231 集中市場漲跌證券數統計】（單位：家）\n\n"
        "整體市場：上漲 5,948（漲停 54）| 下跌 4,843（跌停 232）| 持平 1,046 | 未成交 27,206 | 無比價 3,432\n"
        "股票：上漲 554（漲停 24）| 下跌 412（跌停 0）| 持平 96 | 未成交 15 | 無比價 14")
    assert "2011 年 8 月" in _tools("/MI_INDEX", NO_DATA)["get_market_gain_loss_statistics"]("20090105")
