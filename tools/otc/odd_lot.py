"""OTC odd-lot (零股) trading data from TPEx openapi."""

from typing import Optional
from fastmcp import FastMCP
from utils import TWSEAPIClient, DEFAULT_DISPLAY_LIMIT, format_titled_list, plain
from toolkit import Limit, Offset, StockCode, handle_api_errors
from sources.tpex.openapi import otc_odd_lots


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register OTC odd-lot trading tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_otc_odd_lot(stock_no: StockCode = "", limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上櫃零股（不足一張）交易行情，包含零股成交價、成交量、成交金額。
        可指定股票代號只查單一個股。

        回傳：每支上櫃股的零股成交價、成交股數、成交金額、最佳買/賣價與股數

        Args:
            stock_no: 股票代號（選填），若指定則只回傳該股票的零股資料
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        lots = otc_odd_lots(_client)
        if not lots:
            return "查無上櫃零股交易資料"
        day = lots[0].date
        if stock_no:
            lots = [lot for lot in lots if lot.code == stock_no]
            if not lots:
                return f"查無上櫃股票代號 {stock_no} 的零股交易資料"
        return format_titled_list(lots, f"上櫃零股交易行情 {day}", lambda lot: (
            f"{lot.code} {lot.name} | 價: {plain(lot.price)} | 股數: {plain(lot.volume)} | 金額: {plain(lot.value)} | "
            f"最佳買: {plain(lot.bid)}（{plain(lot.bid_volume)} 股） | 最佳賣: {plain(lot.ask)}（{plain(lot.ask_volume)} 股）"
        ), limit, offset, data_type="上櫃零股交易資料")
