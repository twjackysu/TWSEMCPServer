"""OTC (TPEx) market index data from TPEx openapi."""

from typing import Optional
from fastmcp import FastMCP
from utils import TWSEAPIClient, DEFAULT_DISPLAY_LIMIT, format_titled_list, plain
from toolkit import Limit, Offset, handle_api_errors
from sources.tpex.openapi import otc_index_days


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register OTC index tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_otc_index(limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢櫃買市場（上櫃）指數本月每日行情，包含開高低收、漲跌點數。

        回傳：櫃買指數本月每個交易日的日期（西元）、開盤、最高、最低、收盤、漲跌

        Args:
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        days = otc_index_days(_client)
        if not days:
            return "查無櫃買指數資料"
        return format_titled_list(days, "櫃買市場指數", lambda d: (
            f"{d.date} | 開: {plain(d.open)} | 高: {plain(d.high)} | 低: {plain(d.low)} | 收: {plain(d.close)} | "
            f"漲跌: {plain(d.change)}"
        ), limit, offset, data_type="櫃買指數資料")
