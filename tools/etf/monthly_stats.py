"""ETF monthly scale, holders, creations/redemptions and regular-investment flows.

Source: SITCA ETF zone (``sources.sitca.etf_zone``), every issuer's domestic ETFs from 2007-01 to last month. One ETF's
history is read month by month by 基金統編 because the older months have no 證券代號.
"""

from decimal import Decimal
from typing import Annotated, List, Literal, Optional, Tuple

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from sources.sitca.etf_zone import EtfMonth, etf_month, monthly_report, report_months
from utils import TWSEAPIClient
from pydantic import Field
from toolkit import StockCode, YearMonth, handle_api_errors
from utils.deadline import time_budget

MAX_MONTHS = 24
MAX_LIST = 100
# Seconds for one ETF's history: a month is a request of 2-4 s on their side.
HISTORY_BUDGET = 120

SortBy = Literal["scale", "holders", "net_flow", "regular"]  # SORTS
SORTS = {
    "scale": ("規模", lambda m: m.scale),
    "holders": ("受益人數", lambda m: m.holders),
    "net_flow": ("淨申購金額", lambda m: m.net_flow),
    "regular": ("定期定額扣款金額", lambda m: m.regular_amount),
}


def _yi(value: Decimal, signed: bool = False) -> str:
    return f"{value / 10**8:{'+' if signed else ''},.1f} 億"


def format_month(m: EtfMonth, previous: Optional[EtfMonth] = None) -> str:
    change = f"，較前月 {m.holders - previous.holders:+,.0f}" if previous is not None else ""
    return (
        f"規模 {_yi(m.scale)}（市占 {m.market_share}）| 淨值 {m.nav} | 受益權單位數 {m.units:,.0f} | "
        f"受益人數 {m.holders:,.0f}（自然人 {m.individuals:,.0f}／法人 {m.institutions:,.0f}）{change} | "
        f"申購 {_yi(m.subscribed)}／買回 {_yi(m.redeemed)}（淨 {_yi(m.net_flow, True)}）| "
        f"定期定額 {m.regular_count:,.0f} 筆、{m.regular_accounts:,.0f} 戶、{_yi(m.regular_amount)}"
    )


def same_class(rows: List[EtfMonth], latest: EtfMonth) -> Optional[EtfMonth]:
    """The row of ``latest``'s share class among one fund's rows of another month (a fund has a row per class)."""
    return (next((r for r in rows if r.code == latest.code), None)
            or next((r for r in rows if r.share_class == latest.share_class), None)
            or (rows[0] if len(rows) == 1 else None))


def monthly_history(client: TWSEAPIClient, latest: EtfMonth, latest_ym: str,
                    months: List[str]) -> List[Tuple[str, EtfMonth]]:
    """(YYYYMM, row) for each of ``months`` (newest first) until the one before the fund existed."""
    series = []
    for ym in months:
        row = latest if ym == latest_ym else same_class(monthly_report(client, ym, fund_id=latest.fund_id), latest)
        if row is None:
            break
        series.append((ym, row))
    return series


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register the ETF monthly statistics tool."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_etf_monthly_stats(code: StockCode = "", months: Annotated[int, Field(ge=1, le=MAX_MONTHS)] = 6, period: YearMonth = "",
                              sort_by: SortBy = "scale", limit: Annotated[int, Field(ge=1, le=MAX_LIST)] = 30) -> str:
        """查詢 ETF 每月統計（投信投顧公會月報，涵蓋所有投信、上市與上櫃）：基金規模與市占、
        單位淨值、受益權單位數、受益人數（自然人／法人）、當月申購與買回金額、定期定額扣款
        筆數／戶數／金額。資料自 2007 年起，通常於次月中旬公布上月資料。
        指定 code 時列出該 ETF 逐月趨勢；不指定時列出單月全市場排行。

        回傳：每月（或每檔）的規模、市占、淨值、單位數、受益人數、申購買回與定期定額資料

        Args:
            code: ETF 代號，例如 "0050"、"00679B"（留空＝單月排行）
            months: 指定 code 時的月數（預設 6，最多 24；每多一個月多一次查詢，約 2–4 秒）
            period: 月份 西元 YYYYMM（選填，留空＝最新一個月）。指定 code 時為趨勢的最新月份
            sort_by: 排行依據：scale（規模，預設）、holders（受益人數）、net_flow（淨申購金額）、
                regular（定期定額扣款金額）
            limit: 排行筆數（預設 30，最多 100）
        """
        all_months = report_months(_client)
        if period and period not in all_months:
            raise ToolError(f"period 必須是 YYYYMM 且介於 {all_months[-1]}～{all_months[0]}")
        start = all_months.index(period) if period else 0
        ym = all_months[start]

        if code:
            # Resolve the code to its 基金統編 in the newest month: older months have no 證券代號.
            latest = etf_month(_client, all_months[0], code)
            if latest is None:
                return f"查無 ETF 代號 {code} 的投信投顧公會月報資料（期貨 ETF、外幣級別或尚未公布月報的新 ETF 不在此資料中）"
            with time_budget(HISTORY_BUDGET, "請減少 months；已查到的月份會保留 6 小時，稍後重試會從中斷處繼續"):
                series = monthly_history(_client, latest, all_months[0], all_months[start:start + months])
            if not series:
                return f"{code} 在 {ym[:4]}-{ym[4:]} 尚無月報資料"
            previous = [m for _ym, m in series[1:]] + [None]
            return "\n".join(
                [f"【{code} {latest.short_name} 每月統計】{latest.fund_name}（共 {len(series)} 個月，由新到舊）\n"]
                + [f"{y[:4]}-{y[4:]} | {format_month(m, prev)}" for (y, m), prev in zip(series, previous, strict=True)])

        rows = monthly_report(_client, ym)
        if not rows:
            return f"查無 {ym[:4]}-{ym[4:]} 的 ETF 月報資料"
        label, key = SORTS[sort_by]
        ranked = sorted(rows, key=key, reverse=True)[:limit]
        return "\n".join(
            [f"【ETF {label}排行】{ym[:4]}-{ym[4:]}（共 {len(rows)} 檔，列出前 {len(ranked)} 檔）\n"]
            + [f"{i}. {f'{m.code} {m.short_name}' if m.code else m.fund_name} | {format_month(m)}"
               for i, m in enumerate(ranked, 1)])
