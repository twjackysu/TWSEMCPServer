"""證交所報表共用的回應檢查：來源說「沒有資料」才是沒有資料，回應格式變了一律報錯（不打網路）。"""

from datetime import date

import pytest

from sources.twse.bfi82u import institutional_amounts
from sources.twse.bfiauu import block_trades
from sources.twse.bwibbu_d import valuation_ratios
from sources.twse.fmnptk import yearly_trading
from sources.twse.fmsrfk import monthly_trading
from sources.twse.fmtqik import market_turnover
from sources.twse.mi_5mins import order_statistics
from sources.twse.mi_5mins_hist import taiex_history
from sources.twse.mi_index import index_quotes, market_breadth, stock_quotes
from sources.twse.mi_margn import margin_balances
from sources.twse.mi_qfiis import foreign_holdings
from sources.twse.report import fetch_report
from sources.twse.stock_day import stock_day_month
from sources.twse.stock_day_avg import monthly_closes
from sources.twse.t86 import t86_flows
from sources.twse.twt49u import exright_results
from sources.twse.twt93u import short_sale_lending_balances
from sources.twse.twtasu import short_lending_sales
from sources.twse.twtb4u import day_trading
from tests.offline import OfflineClient
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline

DAY = "20261227"
READERS = {
    "T86": t86_flows, "MI_MARGN": margin_balances, "MI_QFIIS": foreign_holdings, "TWTB4U": day_trading,
    "FMTQIK": market_turnover, "MI_5MINS_HIST": taiex_history, "MI_INDEX 個股": stock_quotes, "MI_INDEX 指數": index_quotes,
    "MI_INDEX 漲跌家數": market_breadth, "MI_5MINS": order_statistics,
    "BWIBBU_d": valuation_ratios, "BFI82U": institutional_amounts,
    "STOCK_DAY": lambda c: stock_day_month(c, "2330", 2026, 12), "STOCK_DAY_AVG": lambda c: monthly_closes(c, "2330"),
    "FMSRFK": lambda c: monthly_trading(c, "2330"), "FMNPTK": lambda c: yearly_trading(c, "2330", DAY),
    "BFIAUU": lambda c: block_trades(c, DAY), "TWT93U": lambda c: short_sale_lending_balances(c, DAY),
    "TWTASU": lambda c: short_lending_sales(c, DAY),
    "TWT49U": lambda c: exright_results(c, date(2026, 12, 27), date(2026, 12, 27)),
}


@pytest.mark.parametrize("reader", READERS.values(), ids=READERS)
@pytest.mark.parametrize("reply", [{"status": "OK", "rows": []}, {"stat": "OK", "rows": []}, {"stat": ""}],
                         ids=["no stat", "OK without data", "blank stat"])
def test_a_changed_reply_is_an_error_not_no_data(reader, reply):
    with pytest.raises(UpstreamFormatError, match="回應不再有 stat／data"):
        reader(OfflineClient({"": reply}))


def test_empty_parameters_are_left_out():
    seen = []
    client = OfflineClient({"": lambda params, _body: seen.append(params) or {"stat": "很抱歉，沒有符合條件的資料!"}})
    assert fetch_report(client, "https://x/a", "X", 0, date="", type="IND")["stat"].startswith("很抱歉")
    assert seen == [{"response": "json", "type": "IND"}]
