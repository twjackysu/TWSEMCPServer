"""測試 mis.twse.com.tw 即時報價 API：透過 sources/twse/mis_quotes.py 讀，代號、名稱、市場、成交價、昨收的欄位消失時
gateway 丟 UpstreamFormatError。"""

import pytest

from sources.twse.mis_quotes import MIS_URL, realtime_quotes
from tests.helpers import fetch_or_skip, gateway_or_skip


def test_quotes_of_both_markets():
    """tse_／otc_ 前綴標明市場；前綴不符的代號回佔位物件，工具據此改查上櫃."""
    listed = gateway_or_skip(realtime_quotes, "tse", ["2330", "6488"])
    if not listed:
        pytest.skip("MIS 目前沒有回傳報價（上游無資料，非 interface 變更）")
    assert [(q.code, q.market) for q in listed] == [("2330", "tse")]
    assert [(q.code, q.market) for q in gateway_or_skip(realtime_quotes, "otc", ["2330", "6488"])] == [("6488", "otc")]


def test_optional_fields_exist():
    """其餘欄位消失時工具只會顯示 "-"，所以在這裡擋."""
    items = fetch_or_skip(MIS_URL, params={"ex_ch": "tse_2330.tw", "json": 1, "delay": 0})["msgArray"]
    if not items:
        pytest.skip("MIS 目前沒有回傳報價（上游無資料，非 interface 變更）")
    missing = [f for f in ("o", "h", "l", "v", "t", "d", "u", "w", "a", "b", "f", "g") if f not in items[0]]
    assert not missing, f"MIS 欄位已變更，缺少 {missing}：{sorted(items[0])}"
    assert all("_" in items[0][f] or items[0][f] == "-" for f in "abfg"), "五檔價量不再以 _ 分隔"
