"""測試 openapi.taifex.com.tw 仍在使用的端點：全部透過 sources/taifex/openapi.py 讀，欄位改名或消失時 gateway 丟
UpstreamFormatError。"""

import pytest

from sources.taifex.openapi import (
    annual_volumes,
    index_margins,
    index_options_oi_change,
    monthly_statistics,
    option_deltas,
    stock_futures,
    stock_futures_margins,
)
from tests.helpers import gateway_or_skip, records_or_skip


def test_option_deltas():
    deltas = records_or_skip(gateway_or_skip(option_deltas), "DailyOptionsDelta")
    txo = [d for d in deltas if d.contract == "TXO"]
    assert txo, "DailyOptionsDelta 不再有 TXO"
    assert {d.side for d in txo} == {"買權", "賣權"}, "CallPut 不再是 買權／賣權（工具依此篩選）"
    assert any(d.delta is not None for d in txo), "Delta 讀不出數字"


def test_index_options_oi_change():
    oi = gateway_or_skip(index_options_oi_change)
    if oi is None:
        pytest.skip("va01 目前沒有資料（上游無資料，非 interface 變更）")
    assert oi.open_interest is not None and oi.change is not None, f"va01 讀不出數字：{oi}"


def test_index_margins():
    margins = records_or_skip(gateway_or_skip(index_margins), "IndexFuturesAndOptionsMargining")
    assert margins[0].initial is not None, f"保證金讀不出數字：{margins[0]}"


def test_stock_futures_margins():
    margins = records_or_skip(gateway_or_skip(stock_futures_margins), "SingleStockFuturesMargining")
    assert margins[0].initial_rate.endswith("%"), f"保證金率不再附 %：{margins[0]}"


def test_annual_volumes():
    volumes = records_or_skip(gateway_or_skip(annual_volumes), "AnnualTradingVolume")
    assert any(v.contract == "TX" and v.volume is not None for v in volumes), "AnnualTradingVolume 不再有 TX 的成交量"


@pytest.mark.parametrize("market", ["futures", "options"])
def test_monthly_statistics(market):
    (first, *_rest) = records_or_skip(gateway_or_skip(monthly_statistics, market), f"MonthlyTradingStatistics {market}")
    assert first.total is not None and all(i.buy is not None for i in first.investors), f"月統計讀不出數字：{first}"


def test_stock_futures_list():
    """get_daily_futures_market_report／get_futures_intraday 用 SSFLists 把股票代號換成股票期貨契約."""
    assert gateway_or_skip(stock_futures, "2330"), "SSFLists 找不到 2330 的股票期貨"
