"""sources/tpex/report.py：櫃買網站 gateway 共用的請求與檢查（不打網路）。

櫃買對查不到的日期、類別、代號一律回 stat "ok" 加上空的 data（2026-12-31 以假日、1995 年、2027 年逐頁實測），
所以缺了 stat、tables 或 data 的回應是格式變更，不能說成「查無資料」。
"""

from datetime import date

import pytest

from sources.tpex.daily_quotes import otc_daily_quotes
from sources.tpex.etf import tpex_etf_detail, tpex_etfs
from sources.tpex.ex_daily_q import otc_exright_results
from sources.tpex.insti_daily import tpex_flows
from sources.tpex.insti_summary import otc_institutional_amounts
from sources.tpex.margin_balance import otc_margin_balances
from sources.tpex.pe_qry_date import otc_valuation_ratios
from sources.tpex.qfii import otc_foreign_holdings
from sources.tpex.report import found_report
from sources.tpex.trading_stock import trading_stock_month
from tests.offline import OfflineClient
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline

READERS = {
    "/afterTrading/otc": otc_daily_quotes,
    "/afterTrading/peQryDate": otc_valuation_ratios,
    "/margin/balance": otc_margin_balances,
    "/insti/qfii": otc_foreign_holdings,
    "/insti/summary": otc_institutional_amounts,
    "/insti/dailyTrade": tpex_flows,
    "/afterTrading/tradingStock": lambda client: trading_stock_month(client, "6488", 2026, 10),
    "/bulletin/exDailyQ": lambda client: otc_exright_results(client, date(2026, 12, 1), date(2026, 12, 31)),
    "/ETF/list": lambda client: tpex_etfs(client, "domestic"),
    "/ETF/detail": lambda client: tpex_etf_detail(client, "domestic", "006201"),
}
CHANGED = {
    "not an object": [],
    "text": "維護中",
    "no stat": {"tables": [{"data": []}]},
    "no tables": {"stat": "ok"},
    "empty tables": {"stat": "ok", "tables": []},
    "data renamed": {"stat": "ok", "tables": [{"fields": [], "rows": [["6488"]]}]},
    "data is null": {"stat": "ok", "tables": [{"fields": [], "data": None}]},
    "another stat": {"stat": "error", "tables": [{"data": []}]},
}


@pytest.mark.parametrize("reply", CHANGED.values(), ids=CHANGED.keys())
@pytest.mark.parametrize("path", READERS)
def test_a_changed_reply_is_never_no_data(path, reply):
    with pytest.raises(UpstreamFormatError, match="tables|JSON 物件"):
        READERS[path](OfflineClient({path: reply}))


def test_the_request_and_what_comes_back():
    seen = []

    def route(params, _body):
        seen.append(params)
        return {"stat": "ok", "date": "20250103", "tables": [{"data": [["1"]] if "date" in params else []}]}

    client = OfflineClient({"/x": route})
    assert found_report(client, "https://tpex/x", "X", 60, "20250103", type="EW") == ("20250103", {"data": [["1"]]})
    assert found_report(client, "https://tpex/x", "X", 60, type="EW") is None
    assert seen == [{"type": "EW", "date": "2025/01/03", "response": "json"}, {"type": "EW", "response": "json"}]
