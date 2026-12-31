"""Margin trading (融資融券) balances of listed stocks, latest or any past date.

Replaces the OpenAPI /exchangeReport/MI_MARGN tool (get_margin_trading_info): it only
served the latest day and on 2026-09-29 carried the same stocks and values as this
endpoint's per-stock table, without the market-wide 信用交易統計 table.
Read through the MI_MARGN gateway (``sources.twse.mi_margn``).
"""

from datetime import datetime, timedelta
from typing import Optional, Tuple
from fastmcp import FastMCP
from sources.twse.mi_margn import DETAIL_FIELDS, MarginBalance, MarginDay, margin_balances
from utils import TWSEAPIClient, DEFAULT_DISPLAY_LIMIT, printed
from utils.date_helper import LATEST_LOOKBACK_DAYS
from utils.deadline import time_budget
from toolkit import Limit, Offset, StockCode, TradingDate, format_stock_list, handle_api_errors

LOOKUP_BUDGET = 60  # seconds for the walk back to a trading day; normally one to four requests


def latest_balances(client: TWSEAPIClient, date: str) -> Tuple[Optional[MarginDay], str]:
    """The balances of ``date`` or, when it is not a trading day, of the last one before it; with their date."""
    if not date:  # without a date the endpoint serves the latest trading day
        day = margin_balances(client)
        return day, (day.date if day else "") or "最新交易日"
    asked = datetime.strptime(date, "%Y%m%d")
    with time_budget(LOOKUP_BUDGET, "可直接指定交易日，或稍後再試"):
        for days_back in range(LATEST_LOOKBACK_DAYS):
            served = f"{asked - timedelta(days=days_back):%Y%m%d}"
            day = margin_balances(client, served)
            if day is not None:
                return day, served
    return None, date


def format_totals(day: MarginDay) -> str:
    lines = ["全市場信用交易統計（買進/賣出/償還/前日餘額/今日餘額）:"]
    for t in day.totals:
        lines.append("  " + " | ".join([t.item] + [printed(v) for v in (t.buy, t.sell, t.repaid, t.previous, t.today)]))
    return "\n".join(lines) + "\n\n"


def format_balance(b: MarginBalance) -> str:
    figures = [b.margin.buy, b.margin.sell, b.margin.repaid, b.margin.previous, b.margin.today,
               b.margin.next_day_limit, b.short.buy, b.short.sell, b.short.repaid, b.short.previous,
               b.short.today, b.short.next_day_limit, b.offset]
    return " | ".join([b.code, b.name] + [printed(v) for v in figures] + [b.note])


# 欄位名稱照證交所公布的寫法（融資、融券各有一組買進…次一營業日限額）
COLUMNS = "欄位: " + " | ".join(field.split("/")[-1] for field in DETAIL_FIELDS) + "\n"


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register margin balance tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_margin_balance(date: TradingDate = "", stock_no: StockCode = "", name: str = "",
                           limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上市股票融資融券餘額：預設最新交易日，也可指定過去日期，用於判斷槓桿水位與多空情緒。
        若指定日期非交易日，會自動往前尋找最近的交易日資料。
        未指定個股時附上全市場信用交易統計（融資、融券、融資金額）。上櫃股票請用 get_otc_margin_balance。

        回傳：每支股票的融資買進、賣出、餘額、融券賣出、買進、餘額、資券互抵等資料

        Args:
            date: 查詢日期 西元 YYYYMMDD（選填，留空＝最新交易日）
            stock_no: 股票代號（選填），若指定則只回傳該股票的融資融券資料
            name: 股票名稱關鍵字（選填）
            limit: 回傳筆數上限（預設 50）。全市場約 1300 檔，未分頁的完整輸出逾 100KB
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        day, served = latest_balances(_client, date)
        if day is None:
            return (f"查無 {date}（含）之前 {LATEST_LOOKBACK_DAYS} 天內的融資融券資料" if date
                    else "查無最新交易日的融資融券資料")
        totals = format_totals(day) if day.totals and not stock_no and not name else ""
        return format_stock_list(day.balances, f"融資融券餘額 - {served}", format_balance, limit, offset,
                                 stock_no=stock_no, name=name, data_type=f"{served} 的融資融券資料",
                                 note=f"原查詢 {date}，實際資料日 {served}" if date and served != date else "",
                                 preface=totals + COLUMNS)
