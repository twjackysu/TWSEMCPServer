"""ETF units outstanding, estimated NAV and premium/discount — today, every issuer (TWSE MIS all_etf.txt, read by
``sources.twse.mis_etf``)."""

from typing import Annotated, Literal, Optional

from fastmcp import FastMCP
from sources.twse.mis_etf import EtfNav, etf_navs
from utils import TWSEAPIClient, fixed
from pydantic import Field
from toolkit import StockCode, handle_api_errors

MAX_LIST = 100

SortBy = Literal["scale", "premium", "discount", "creation", "redemption"]  # SORTS
SORTS = {
    "scale": ("規模", lambda r: r.scale or 0, True),
    "premium": ("溢價", lambda r: r.premium if r.premium is not None else float("-inf"), True),
    "discount": ("折價", lambda r: r.premium if r.premium is not None else float("inf"), False),
    "creation": ("單位數增加（淨申購）", lambda r: r.change or 0, True),
    "redemption": ("單位數減少（淨買回）", lambda r: r.change or 0, False),
}


def format_row(r: EtfNav) -> str:
    prior = fixed(r.prior_nav, 4) if r.prior_nav is not None else (r.prior_nav_text or "-")
    scale = f"{r.scale / 1e8:,.1f} 億元" if r.scale is not None else "-"
    return (
        f"{r.code} {r.name} | 市價 {fixed(r.price)} | 預估淨值 {fixed(r.est_nav, 4)} | "
        f"折溢價 {fixed(r.premium, signed=True)}% | 前日淨值 {prior} | "
        f"已發行單位數 {fixed(r.units, 0)}（較前日 {fixed(r.change, 0, signed=True)}）| 規模約 {scale}"
    )


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register the ETF daily NAV / premium tool."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_etf_daily_nav(code: StockCode = "", sort_by: SortBy = "scale", limit: Annotated[int, Field(ge=1, le=MAX_LIST)] = 30) -> str:
        """查詢 ETF 當日已發行單位數（較前日增減＝淨申購／買回）、預估淨值、折溢價與規模，
        涵蓋所有投信、上市與上櫃（含債券 ETF、期貨 ETF）。盤中為投信即時預估淨值（約 15 秒更新），
        收盤後為當日最終數字。可用來檢查是否溢價過高、哪些 ETF 正大量申購或買回。

        回傳：每檔 ETF 的市價、預估淨值、折溢價(%)、前日淨值、已發行單位數與較前日增減、
        規模估計（已發行單位數 × 前日淨值）與資料時間

        Args:
            code: ETF 代號，可用逗號查多檔，例如 "0050" 或 "0050,00878,00679B"（留空＝列排行）
            sort_by: 未指定 code 時的排序：scale（規模，預設）、premium（溢價最高）、
                discount（折價最深）、creation（單位數增加最多）、redemption（單位數減少最多）
            limit: 排行筆數（預設 30，最多 100）
        """
        rows = etf_navs(_client)
        if not rows:
            return "目前查無 ETF 淨值揭露資料"
        latest = max(r.date for r in rows)

        codes = [c.strip().upper() for c in code.split(",") if c.strip()]
        if codes:
            by_code = {r.code: r for r in rows}
            found = [by_code[c] for c in codes if c in by_code]
            missing = [c for c in codes if c not in by_code]
            if not found:
                return f"查無 ETF 代號 {', '.join(missing)} 的淨值揭露資料"
            lines = [f"【ETF 單位數與淨值】資料日期 {latest[:4]}-{latest[4:6]}-{latest[6:]}\n"]
            lines += [f"{format_row(r)} | 更新 {r.time}" for r in found]
            if missing:
                lines.append(f"\n查無：{', '.join(missing)}")
            return "\n".join(lines)

        label, key, reverse = SORTS[sort_by]
        ranked = sorted(rows, key=key, reverse=reverse)[:limit]
        lines = [f"【ETF {label}排行】資料日期 {latest[:4]}-{latest[4:6]}-{latest[6:]}（共 {len(rows)} 檔，列出前 {len(ranked)} 檔）\n"]
        lines += [f"{i}. {format_row(r)}" for i, r in enumerate(ranked, 1)]
        return "\n".join(lines)
