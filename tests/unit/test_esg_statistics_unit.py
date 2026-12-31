"""tools/company/esg.py 的三支全市場清單與 tools/market/statistics.py（不打網路）。"""

import pytest

from tests.helpers import register_module_tools
from tests.offline import OfflineClient
from tools.company import esg
from tools.market import statistics

pytestmark = pytest.mark.offline

LOSS = "因與反競爭行為條例相關的法律訴訟而造成的金錢損失總額(仟元)"


def _row(code, name, **values):
    return {"報告年度": "114", "公司代號": code, "公司名稱": name, **values}


def test_only_companies_with_a_value_are_listed():
    rows = [_row("1210", "大成", **{LOSS: "500000.000"}), _row("2330", "台積電", **{LOSS: "0"}),
            _row("2317", "鴻海", **{LOSS: "N/A"}), _row("3312", "弘憶股", **{LOSS: "252.000"})]
    tool = register_module_tools(esg, OfflineClient({"/opendata/t187ap46_L_20": rows}))["get_companies_with_anticompetitive_losses"]
    assert tool() == ("共有 2 筆上市公司反競爭行為法律訴訟損失：\n\n"
                      "- 大成 (1210): 500000.000 千元 (報告年度: 114)\n- 弘憶股 (3312): 252.000 千元 (報告年度: 114)\n")
    assert "大成" not in tool(limit=1, offset=1) and "弘憶股" in tool(limit=1, offset=1)


def test_a_company_with_any_of_the_inclusive_finance_figures_is_listed():
    empty = {esg._LOANS: "0", esg._LOAN_BALANCE: "0.000", esg._TRAINEES: "N/A"}
    rows = [_row("2801", "彰銀", **{**empty, esg._TRAINEES: "9983"}), _row("2330", "台積電", **empty)]
    text = register_module_tools(esg, OfflineClient({"/opendata/t187ap46_L_17": rows}))["get_companies_with_inclusive_finance_data"]()
    assert "彰銀 (2801) [報告年度: 114]" in text and "金融教育參與人數: 9983 人" in text and "台積電" not in text


@pytest.mark.parametrize("endpoint, tool", [(s.endpoint, s.name) for s in esg.ESG_LIST_TOOLS])
def test_no_company_reporting_a_value_says_so(endpoint, tool):
    fn = register_module_tools(esg, OfflineClient({endpoint: [_row("2330", "台積電")]}))[tool]
    assert "無" in fn() or "沒有" in fn()


def test_five_second_statistics_show_the_latest_rows():
    rows = [{"Time": f"09000{i}", **{field: str(i) for field in statistics.CUMULATIVE_FIELDS.values()}} for i in range(5)]
    tool = register_module_tools(statistics, OfflineClient({"/exchangeReport/MI_5MINS": rows}))["get_real_time_trading_stats"]
    text = tool(limit=2)
    assert text.startswith("最新5秒委託成交統計 (共 5 筆，顯示最新 2 筆):")
    assert "時間: 090002" not in text and text.index("時間: 090003") < text.index("時間: 090004")
    assert "  累計成交金額(百萬): 4" in text
