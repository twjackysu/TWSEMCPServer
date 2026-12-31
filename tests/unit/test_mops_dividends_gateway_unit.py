"""sources/mops/dividends.py 的離線測試：MOPS t05st09_2 的回應解析（不打網路）。"""

import pytest

from sources.mops.dividends import COLUMNS, PREFERRED_NAME, dividend_history
from tests.offline import OfflineClient
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline

# 2026-12-31 擷取的欄位順序（特別股多最前面一欄「特別股代號/名稱」）
TITLES = [
    "決議（擬議）進度", "股利所屬年（季）度", "股利所屬期間", "期別", "董事會決議（擬議）股利分派日", "股東會日期",
    "期初未分配盈餘/待彌補虧損（元）", "本期淨利（淨損）（元）", "可分配盈餘（元）", "分配後期未分配盈餘（元）",
    ("股東配發內容", ["盈餘分配之現金股利（元/股）", "法定盈餘公積發放之現金（元/股）", "資本公積發放之現金（元/股）",
                  "股東配發之現金（股利）總金額（元）", "盈餘轉增資配股（元/股）", "法定盈餘公積轉增資配股（元/股）",
                  "資本公積轉增資配股（元/股）", "股東配股總股數（股）"]),
    "股利分派之公司章程", "備註", "普通股每股面額",
]


def _titles(names):
    return [{"main": n, "sub": []} if isinstance(n, str) else
            {"main": n[0], "sub": [{"main": sub, "sub": []} for sub in n[1]]} for n in names]


def common_row(year, cash):
    return ["股東會確認", year, "114/01/01~114/12/31", 1, "115/04/28", "115/06/12", "15,154,947,089", "107,141,920,111",
            "113,458,511,755", "58,414,900,233", cash, "0.0", "0.0", "51,342,235,448", "0.0", "0.0", "0.0", "0",
            "<a target='_blank' href='https://x'>章程</a>", "", "新台幣10元"]


def preferred_row(stock, cash):
    return [stock] + common_row("114年年度", cash)


def reply(common=(), preferred=(), titles=TITLES):
    return {"marketName": "上市公司", "companyAbbreviation": "台積電",
            "commonStock": {"titles": _titles(titles), "data": list(common)},
            "specialStock": {"titles": _titles([PREFERRED_NAME, *titles]), "data": list(preferred)}}


def _client(result, code=200, seen=None):
    def route(_params, body):
        if seen is not None:
            seen.append(dict(body))
        return {"code": code, "message": "", "result": result}

    return OfflineClient({"/mops/api/t05st09_2": route})


def test_common_and_preferred_stock():
    seen = []
    history = dividend_history(_client(reply([common_row("114年年度", "3.5")], [preferred_row("2882A 國泰特", "2.526")]), seen=seen),
                               "2882", 112, 114)
    assert seen == [{"companyId": "2882", "dataType": "2", "firstYear": "112", "lastYear": "114", "queryType": "2"}]
    assert history is not None and history.name == "台積電"
    (common,), (preferred,) = history.common, history.preferred
    assert tuple(common.values) == COLUMNS and common.stock == ""
    assert common.values["盈餘分配之現金股利（元/股）"] == "3.5" and common.values["股東會日期"] == "115/06/12"
    assert common.values["本期淨利（淨損）（元）"] == "107,141,920,111"
    assert (preferred.stock, preferred.values["盈餘分配之現金股利（元/股）"]) == ("2882A 國泰特", "2.526")


def test_columns_are_found_by_name_and_html_is_stripped():
    row = common_row("114年年度", "3.5")
    row[0] = "<b>董事會決議</b>"
    moved = reply([row[1:2] + row[:1] + row[2:]], titles=[TITLES[1], TITLES[0], *TITLES[2:]])
    history = dividend_history(_client(moved), "2330", 114, 114, "board")
    assert history is not None
    assert list(history.common[0].values.values())[:2] == ["董事會決議", "114年年度"]


def test_no_distributions_and_no_such_company():
    history = dividend_history(_client(reply()), "6488", 100, 102)  # 沒有配發：titles 還在、data 是空的
    assert history is not None and history.common == [] and history.preferred == []
    assert dividend_history(_client(None, code=406), "9999", 114, 114) is None


def test_changed_columns_are_format_errors():
    renamed = [t if t != "股東會日期" else "股東常會日期" for t in TITLES]
    with pytest.raises(UpstreamFormatError, match="股東會日期"):
        dividend_history(_client(reply([common_row("114年年度", "3.5")], titles=renamed)), "2330", 114, 114)
    with pytest.raises(UpstreamFormatError, match="有 20 欄"):
        dividend_history(_client(reply([common_row("114年年度", "3.5")[:-1]])), "2330", 114, 114)
