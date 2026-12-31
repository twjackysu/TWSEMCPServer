"""Dividend and rights schedule related tools for Taiwan Stock Exchange MCP server."""

from typing import Optional
from fastmcp import FastMCP
from utils import TWSEAPIClient, format_record_or_no_data, format_records_or_no_data
from toolkit import StockCode, handle_api_errors


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    # Use injected client or fallback to singleton
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_dividend_rights_schedule(code: StockCode = "") -> str:
        """查詢上市股票除權除息預告表：即將除權息的日期（除息日、除權日）、現金股利與配股率。

        Args:
            code: 股票代號（選填）。若指定則只回傳該公司的除權息資訊。
        """
        if code:
            return format_record_or_no_data(_client.fetch_company_data("/exchangeReport/TWT48U_ALL", code), code,
                                            "除權除息預告")
        return format_records_or_no_data(_client.fetch_data("/exchangeReport/TWT48U_ALL"), "除權除息預告")
