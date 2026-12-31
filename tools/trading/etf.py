"""ETF related tools for Taiwan Stock Exchange MCP server."""

from fastmcp import FastMCP

from toolkit import handle_api_errors
from utils import TWSEAPIClient, format_records_or_no_data


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    @mcp.tool
    @handle_api_errors()
    def get_etf_regular_investment_ranking() -> str:
        """查詢定期定額交易戶數統計排行月報表。"""
        data = client.fetch_data("/ETFReport/ETFRank")
        return format_records_or_no_data(data, "定期定額交易戶數統計排行")
