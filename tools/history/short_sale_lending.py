"""TWSE short-sale (融券) and securities-lending (借券) balance/trading history.

Complements tools/history/margin_balance.py's MI_MARGN (融資融券餘額), which does not
cover the securities-lending (借券) side of short selling. Balances come from TWT93U through
sources/twse/twt93u.py, the day's sales from TWTASU through sources/twse/twtasu.py.
"""

from typing import Optional
from fastmcp import FastMCP
from utils import (
    TWSEAPIClient,
    DEFAULT_DISPLAY_LIMIT,
    printed,
)
from toolkit import Limit, Offset, RequiredTradingDate, StockCode, format_stock_list, handle_api_errors
from sources.twse.twt93u import ShortSaleLendingRow, short_sale_lending_balances
from sources.twse.twtasu import ShortLendingSale, short_lending_sales


def format_balance(r: ShortSaleLendingRow) -> str:
    s, b = r.short, r.lending
    if b.old_layout:  # until 2012-03-16
        lending = (f"前日{printed(b.previous)} 賣出{printed(b.sold)} 庫存異動{printed(b.inventory_change)} "
                   f"今日{printed(b.today)} 可使用額度{printed(b.available)}")
    else:
        lending = (f"前日{printed(b.previous)} 當日賣出{printed(b.sold)} 當日還券{printed(b.returned)} "
                   f"調整{printed(b.adjusted)} 當日{printed(b.today)} 次日可限額{printed(b.next_day_limit)}")
    return (
        f"{r.code} {r.name}\n"
        f"  融券: 前日{printed(s.previous)} 賣出{printed(s.sold)} 買進{printed(s.bought)} 現券{printed(s.cash_returned)} "
        f"今日{printed(s.today)} 次日限額{printed(s.next_day_limit)}\n"
        f"  借券: {lending}"
    )


def format_sale(s: ShortLendingSale) -> str:
    return (
        f"{s.code} {s.name} | 融券賣出: 量{printed(s.short_volume)} 金額{printed(s.short_value)} | "
        f"借券賣出: 量{printed(s.lending_volume)} 金額{printed(s.lending_value)}"
    )


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register TWSE short-sale/securities-lending history tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_short_sale_lending_balance_history(date: RequiredTradingDate, stock_no: StockCode = "", name: str = "",
                                                limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢信用額度總量管制餘額表：融券賣出餘額與借券賣出餘額。
        與 get_margin_balance（融資融券）不同，此工具涵蓋借券賣出（證券出借）的餘額面。

        回傳：每支股票的融券（前日餘額/賣出/買進/現券/今日餘額/次一營業日限額）及
        借券（前日餘額/當日賣出/當日還券/當日調整/當日餘額/次一營業日可限額；2012-03-16 以前證交所公布的是
        前日餘額/賣出/庫存異動/今日餘額/可使用額度）

        Args:
            date: 查詢日期，格式 西元 YYYYMMDD，例如 "20260610"（需為交易日）
            stock_no: 股票代號（選填），指定則只回傳該股票
            name: 股票名稱關鍵字（選填）
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        day = short_sale_lending_balances(_client, date)
        if day is None:
            return f"查無 {date} 的信用額度總量管制餘額資料，請確認該日期為交易日（非假日或週末）"

        return format_stock_list(day.rows, day.title or f"{date} 信用額度總量管制餘額表", format_balance, limit, offset,
                                 stock_no=stock_no, name=name, data_type=f"{date} 的信用額度總量管制餘額資料")

    @mcp.tool
    @handle_api_errors()
    def get_short_sale_lending_trades_history(date: RequiredTradingDate, stock_no: StockCode = "", name: str = "",
                                               limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢當日融券賣出與借券賣出成交量值。
        與 get_short_sale_lending_balance_history（餘額）互補，此工具是「當日實際成交」的量與金額。

        回傳：每支股票的融券賣出成交數量/金額、借券賣出成交數量/金額

        Args:
            date: 查詢日期，格式 西元 YYYYMMDD，例如 "20260610"（需為交易日）
            stock_no: 股票代號（選填），指定則只回傳該股票
            name: 股票名稱關鍵字（選填）
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        day = short_lending_sales(_client, date)
        if day is None:
            return f"查無 {date} 的融券借券賣出成交量值資料，請確認該日期為交易日（非假日或週末）"

        return format_stock_list(day.sales, day.title or f"{date} 當日融券賣出與借券賣出成交量值", format_sale, limit, offset,
                                 stock_no=stock_no, name=name, data_type=f"{date} 的融券借券賣出成交量值資料")
