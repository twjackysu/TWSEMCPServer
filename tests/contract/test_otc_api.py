"""測試 tpex.org.tw/openapi 上櫃 API（最新一日）：全部透過 sources/tpex/openapi.py 讀，欄位改名或消失時 gateway 丟
UpstreamFormatError。"""

import pytest

from sources.tpex.openapi import otc_daily_closes, otc_disposals, otc_index_days, otc_odd_lots, otc_warnings
from tests.helpers import gateway_or_skip, records_or_skip


@pytest.mark.parametrize("gateway", [otc_daily_closes, otc_index_days, otc_odd_lots, otc_warnings, otc_disposals],
                         ids=lambda g: g.__name__)
def test_fields_exist(gateway):
    first = records_or_skip(gateway_or_skip(gateway), gateway.__name__)[0]
    assert first.date, f"{gateway.__name__} 的 Date 是空的：{first}"


def test_daily_close_prices_parse():
    """整批都讀不出收盤價，代表價格的寫法變了（沒成交的 "---" 本來就是 None）."""
    quotes = records_or_skip(gateway_or_skip(otc_daily_closes), "tpex_mainboard_daily_close_quotes")
    assert any(q.close is not None and q.volume is not None for q in quotes)
