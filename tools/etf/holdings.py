"""ETF holdings (成分股), every issuer: monthly top 10 or quarterly holdings above 1% of NAV.

Source: SITCA 基金投資明細 (``sources.sitca.fund_holdings``). Those pages list fund names only, so the ETF code is first
resolved in the SITCA ETF zone (基金名稱 + 類型代號), then the holdings of that class are searched for the same name after
removing disclaimers and share-class suffixes (``fund_name_key``). Exact match only — never fuzzy: 正向2倍 and 反向1倍
funds differ by two characters.

Checked 2026-08: 318 of 340 ETFs match; every ETF-class fund in IN2629 matches exactly one
ETF. The 22 others are leveraged/inverse ETFs, which IN2629 does not list (they hold futures
and cash). Daily full portfolios (PCF) exist only on each issuer's website and are not used.
"""


from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from sources.sitca.etf_zone import etf_month, monthly_report, report_months
from sources.sitca.fund_holdings import Holding, fund_name_key, holding_periods, holdings_by_class
from toolkit import StockCode, YearMonth, handle_api_errors
from utils import TWSEAPIClient
from utils.deadline import time_budget

# Time for one call's requests (utils/deadline.py): up to three ETF zone pages and three holdings pages, 2–4 s each.
HOLDINGS_BUDGET = 120


def _amount(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value / 1e8:,.2f} 億元" if abs(value) >= 1e8 else f"{value / 1e4:,.0f} 萬元"


def format_holdings(holdings: list[Holding]) -> list[str]:
    """One ranked line per holding; the quarterly page publishes no 名次, so those are ranked by weight."""
    if not all(h.rank for h in holdings):
        holdings = sorted(holdings, key=lambda h: h.weight or 0, reverse=True)
    return [f"{h.rank or i}. {h.name}{f'（{h.code}）' if h.code else ''} | {h.kind} | "
            f"占淨值 {h.weight_text}% | 金額 {_amount(h.amount)}" for i, h in enumerate(holdings, 1)]


def register_tools(mcp: FastMCP, client: TWSEAPIClient | None = None) -> None:
    """Register the ETF holdings tool."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    @time_budget(HOLDINGS_BUDGET, "已查到的頁面會快取，稍後再試會較快")
    def get_etf_holdings(code: StockCode, period: YearMonth = "", quarterly: bool = False) -> str:
        """查詢 ETF 成分股（constituents）／持股明細（投信投顧公會「基金投資明細」，涵蓋所有投信、上市與上櫃）。
        預設為每月前十大持股（2021-08 起，約次月第 10 個營業日公布上月資料）；
        quarterly=True 改為每季占基金淨資產 1% 以上的全部持股（2021-09 起）。
        每筆列出標的名稱、代號（台股代號或國外 ISIN）、上市／上櫃／國外等種類、占淨值比例與金額。
        槓桿型、反向型 ETF 多半只持有期貨與現金，不在明細中；期貨 ETF 與外幣級別代號不在投信投顧公會資料中。

        回傳：ETF 名稱、資料期間，以及依名次（季資料依占淨值比例）排列的持股與合計占淨值比例

        Args:
            code: ETF 代號，例如 "0050"、"00878"、"00981A"、"00679B"
            period: 月份 西元 YYYYMM（選填，留空＝最新一期）。quarterly=True 時須為季末月，例如 "202606"
            quarterly: False＝每月前十大（預設）；True＝每季占淨值 1% 以上的全部持股
        """
        if not code:
            raise ToolError("請提供 ETF 代號，例如 0050")
        periods = holding_periods(_client, quarterly)
        if period and period not in periods:
            kind = "季末月" if quarterly else "月份"
            raise ToolError(f"period 必須是{kind} YYYYMM，可查 {periods[-1]}～{periods[0]}")
        ym = period or periods[0]
        month = f"{ym[:4]}-{ym[4:]}"

        # The ETF zone gives the fund name and SITCA class the holdings pages are keyed by.
        zone_months = report_months(_client)
        etf = etf_month(_client, zone_months[0], code)
        if etf is None:
            return (f"查無 ETF 代號 {code} 的投信投顧公會資料"
                    "（期貨 ETF、外幣級別代號或尚未公布月報的新 ETF 不在此資料中）")
        short_name = etf.short_name
        # Funds get renamed (兆豐國際臺灣藍籌30 → 兆豐臺灣藍籌30), so for a past period use the
        # name and class the ETF zone shows for that month, found by 基金統編.
        if ym != zone_months[0] and ym in zone_months:
            etf = next(iter(monthly_report(_client, ym, fund_id=etf.fund_id)), etf)

        funds = holdings_by_class(_client, ym, etf.fund_class, quarterly)
        if funds is None:
            return f"查無 {month} 類別 {etf.fund_class} 的基金投資明細"
        target = fund_name_key(etf.fund_name)
        holdings = next((h for name, h in funds.items() if fund_name_key(name) == target), None)
        if holdings is None:
            return (f"{month} 的基金投資明細中沒有 {code} {short_name}（{etf.fund_name}）。"
                    "槓桿型、反向型 ETF 多半只持有期貨與現金而不列入；新 ETF 要等首次申報後才有資料")

        scope = "每季占淨值 1% 以上持股" if quarterly else "每月前十大持股"
        return "\n".join([
            f"【{code} {short_name} 持股明細】{etf.fund_name}",
            f"資料期間 {month}｜{scope}｜共 {len(holdings)} 檔，合計占淨值 {sum(h.weight or 0 for h in holdings):.2f}%\n",
            *format_holdings(holdings)])
