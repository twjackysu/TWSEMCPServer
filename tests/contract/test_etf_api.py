"""Contract tests for the ETF tools' sources (tools/etf/), each read through its gateway, which raises
``UpstreamFormatError`` when a page, column or field it reads is gone.

- SITCA ETF zone (sources/sitca/etf_zone.py): the months offered, both result pages, and the filters by 證券代號 and,
  for the older months without codes, by 基金統編.
- SITCA 基金投資明細 (sources/sitca/fund_holdings.py): period postback + query by class, and fund names that join with
  the ETF zone's names.
- TWSE MIS all_etf.txt (sources/twse/mis_etf.py): per-issuer groups of single-letter fields.
- TPEx website ETF/list and ETF/detail (sources/tpex/etf.py).
t187ap47_L fields are covered by tests/contract/test_api_schemas.py via tool_field_dependencies.py.
"""

import re

import pytest

from sources.sitca.etf_zone import etf_infos, monthly_report, report_months
from sources.sitca.fund_holdings import fund_name_key, holding_periods, holdings_by_class
from sources.tpex.etf import ETF_TYPES, tpex_etf_detail, tpex_etfs
from sources.twse.mis_etf import FIELDS, MIS_ALL_ETF_URL, etf_navs
from tests.helpers import fetch_or_skip, gateway_or_skip

# A month that has 證券代號 and one that predates them (codes "-", only 基金統編).
FIXED_MONTH_WITH_CODES = "202501"
FIXED_MONTH_WITHOUT_CODES = "202001"
TW50_FUND_ID = "98764389"  # 元大台灣卓越50基金 (0050)
# Older than the default (latest) period, so the period postback is exercised.
FIXED_HOLDINGS_MONTH = "202501"
FIXED_HOLDINGS_QUARTER = "202503"


class TestSitcaEtfZone:
    def test_query_page_offers_months(self):
        months = gateway_or_skip(report_months)
        assert FIXED_MONTH_WITH_CODES in months and FIXED_MONTH_WITHOUT_CODES in months

    def test_info_columns(self):
        assert "0050" in {etf.code for etf in gateway_or_skip(etf_infos)}

    def test_statement_columns_and_code_filter(self):
        rows = gateway_or_skip(monthly_report, FIXED_MONTH_WITH_CODES, code="0050")
        assert [r.code for r in rows] == ["0050"], "txtemcode 代號篩選失效"
        assert rows[0].scale and rows[0].holders, f"月報讀不出數字：{rows[0]}"

    def test_statement_fund_id_filter_for_months_without_codes(self):
        rows = gateway_or_skip(monthly_report, FIXED_MONTH_WITHOUT_CODES, fund_id=TW50_FUND_ID)
        assert [r.fund_id for r in rows] == [TW50_FUND_ID], "txtfund 基金統編篩選失效"

    def test_an_unknown_code_is_an_empty_grid(self):
        """查無資料時仍回只有表頭的結果表：gateway 靠它分辨「沒有這檔」和「頁面改版」."""
        assert gateway_or_skip(monthly_report, FIXED_MONTH_WITH_CODES, code="9999X") == []

    def test_statement_whole_market(self):
        rows = gateway_or_skip(monthly_report, FIXED_MONTH_WITH_CODES)
        assert len({r.fund_id for r in rows}) > 1, "不帶篩選條件時不再回傳全部 ETF"


class TestMisAllEtf:
    def test_every_issuer_sends_the_fields(self):
        """gateway 容許個別投信漏欄位（那幾檔顯示 "-"），這裡要求每一檔都有."""
        items = [i for g in fetch_or_skip(MIS_ALL_ETF_URL)["a1"] for i in (g.get("msgArray") or [])]
        if not items:
            pytest.skip("all_etf.txt 目前沒有任何 ETF（上游無資料，非 interface 變更）")
        missing = {k for k in FIELDS if any(k not in i for i in items)}
        assert not missing, f"all_etf.txt 欄位已變更，缺少 {sorted(missing)}"

    def test_codes(self):
        bad = [e.code for e in gateway_or_skip(etf_navs) if not re.fullmatch(r"\d{4,6}[A-Z]?", e.code)]
        assert not bad, f"all_etf.txt 的 a 欄不再是 ETF 代號: {bad[:5]}"


class TestTpexEtfPages:
    """ETF/list 與 ETF/detail 只透過 sources/tpex/etf.py 讀：清單的證券代號依欄名取，規格表每張一列、欄位與值逐一配對；
    欄名或結構改了 gateway 丟 UpstreamFormatError。工具依代號在三種類型的清單中找出 type 再查規格."""

    @pytest.mark.parametrize("etf_type", ETF_TYPES)
    def test_list_types(self, etf_type):
        etfs = gateway_or_skip(tpex_etfs, etf_type)
        assert etfs, f"ETF/list({etf_type}) 沒有任何 ETF"

    def test_bond_list_and_detail(self):
        assert any(e.code == "00679B" for e in gateway_or_skip(tpex_etfs, "bond")), "00679B 不在 ETF/list(bond)"
        sections = gateway_or_skip(tpex_etf_detail, "bond", "00679B")
        spec = next((s for s in sections if s.title == "商品規格"), None)
        assert spec is not None and ("證券代號", "00679B") in spec.items, f"ETF/detail 商品規格表已變更: {sections!r:.300}"


class TestSitcaHoldings:
    """get_etf_holdings 先在 ETF 專區用代號找到基金名稱與類型代號，再到基金投資明細依類別查詢並比對名稱。"""

    @pytest.mark.parametrize("quarterly, period", [(False, FIXED_HOLDINGS_MONTH), (True, FIXED_HOLDINGS_QUARTER)])
    def test_columns_and_period_postback(self, quarterly, period):
        assert period in gateway_or_skip(holding_periods, quarterly)
        funds = gateway_or_skip(holdings_by_class, period, "AH11", quarterly)
        assert funds, f"{period} AH11 沒有結果表"
        # 沒做期間 postback 時伺服器會回第一家投信的全部基金，而不是該類別的 ETF
        tw50 = next((h for name, h in funds.items() if fund_name_key(name) == "元大台灣卓越50基金"), None)
        assert tw50, f"{period} AH11 找不到元大台灣卓越50基金，期間或類別條件可能失效: {list(funds)[:5]}"
        assert all(h.weight is not None and h.name for h in tw50), "持股讀不出名稱或比例（rowspan 結構可能已變更）"

    @pytest.mark.parametrize("fund_class", ["AH11", "AH22"])
    def test_fund_names_join_with_etf_zone(self, fund_class):
        """基金投資明細沒有證券代號，工具靠名稱對回 ETF 專區；兩邊命名規則一變就對不上。"""
        funds = gateway_or_skip(holdings_by_class, FIXED_HOLDINGS_MONTH, fund_class) or {}
        zone = {fund_name_key(e.fund_name) for e in gateway_or_skip(monthly_report, FIXED_HOLDINGS_MONTH) if e.fund_class == fund_class}
        unmatched = [n for n in funds if fund_name_key(n) not in zone]
        assert funds and not unmatched, f"基金投資明細的基金名稱對不回 ETF 專區: {unmatched[:5]}"
