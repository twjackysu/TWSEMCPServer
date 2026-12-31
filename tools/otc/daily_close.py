"""TPEx (上櫃) whole-market daily quotes: latest day from openapi, past dates from the website.

The two sources are not interchangeable, so both are kept behind one tool. On 2026-09-29
they listed the same 11,730 securities, but openapi tpex_mainboard_daily_close_quotes
counts 定價 (fixed-price) trades in volume/amount/count (3,007 cells differed, openapi always
larger) and has 均價 and 次日參考價, while the website's afterTrading/otc excludes 定價 trades
("不含定價") and has neither column — but it is the only one that accepts a past date.
"""

from decimal import Decimal
from typing import Optional
from fastmcp import FastMCP
from utils import TWSEAPIClient, DEFAULT_DISPLAY_LIMIT, plain, printed
from toolkit import Limit, Offset, StockCode, TradingDate, format_stock_list, handle_api_errors
from sources.tpex.daily_quotes import ALL_SECURITIES, STOCKS_AND_ETFS, OtcQuote, otc_daily_quotes
from sources.tpex.openapi import OtcClose, otc_daily_closes

# A past date reads the website's afterTrading/otc (sources/tpex/daily_quotes.py): stocks and ETFs
# (~1,000 rows) first; every security (~10,700 more warrants, ~1.5 MB, which TPEx cut off
# mid-transfer on 1 of 5 test downloads) only when a requested code isn't there (a warrant).


def format_latest(q: OtcClose) -> str:
    def price(value: Optional[Decimal]) -> str:
        return plain(value, blank="---")  # how TPEx marks a price without a trade

    return (
        f"{q.code} {q.name} | 收: {price(q.close)} | 漲跌: {q.change} | 開: {price(q.open)} | 高: {price(q.high)} | "
        f"低: {price(q.low)} | 均價: {price(q.average)} | 量: {plain(q.volume)} | 金額: {plain(q.value)} | "
        f"筆數: {plain(q.transactions)}"
    )


def format_past(q: OtcQuote) -> str:
    def price(value: Optional[Decimal]) -> str:
        return printed(value, blank="----")  # how TPEx marks a price without a trade

    return (
        f"{q.code} {q.name} | 收: {price(q.close)} | 漲跌: {q.change} | 開: {price(q.open)} | "
        f"高: {price(q.high)} | 低: {price(q.low)} | 量: {printed(q.volume)} | 金額: {printed(q.value)} | "
        f"筆數: {printed(q.transactions)} | 最後買/賣: {price(q.last_bid)}/{price(q.last_ask)}"
    )


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register OTC daily close tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_otc_daily(date: TradingDate = "", stock_no: StockCode = "", name: str = "",
                      limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上櫃（OTC）市場的單日收盤行情：預設最新交易日（含權證等全部證券），也可指定過去日期
        （清單為股票及 ETF；指定權證代號時會自動查詢全部證券）。
        可查單一個股或整個市場的快照。單一上櫃股票整月日K請用 get_otc_stock_history。
        注意：指定 date 時資料來自櫃買中心網站，成交量值「不含定價交易」且沒有均價欄；
        不帶 date（最新交易日）時含定價交易並附均價。

        回傳：每支上櫃證券的收盤、漲跌、開高低、成交股數、成交金額、成交筆數（最新交易日另含均價）

        Args:
            date: 查詢日期 西元 YYYYMMDD（選填，留空＝最新交易日）
            stock_no: 股票代號（選填）
            name: 名稱關鍵字（選填）
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        if not date:
            closes = otc_daily_closes(_client)
            if not closes:
                return "查無上櫃市場收盤行情資料"
            return format_stock_list(closes, f"上櫃市場收盤行情 {closes[0].date}", format_latest, limit, offset,
                                     stock_no=stock_no, name=name, data_type="上櫃市場最新收盤行情")

        day = otc_daily_quotes(_client, date, STOCKS_AND_ETFS)
        if day is None:
            return f"查無 {date} 的上櫃收盤行情，請確認該日期為交易日（非假日或週末）"
        quotes, scope = day.quotes, "股票及 ETF"
        if stock_no and not any(q.code == stock_no for q in quotes):
            every = otc_daily_quotes(_client, date, ALL_SECURITIES)
            quotes, scope = every.quotes if every else [], "含權證等全部證券"
        served = day.date or date
        return format_stock_list(quotes, f"{served} 上櫃{scope}收盤行情", format_past, limit, offset,
                                 stock_no=stock_no, name=name, data_type=f"{served} 的上櫃收盤行情",
                                 note="成交量值不含定價交易")
