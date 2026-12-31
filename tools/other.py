"""Other tools for TWSE data."""

from fastmcp import FastMCP
from typing import Optional
from utils import (
    TWSEAPIClient,
    MSG_NO_DATA,
    format_list_response,
    create_simple_list_formatter,
)
from toolkit import ListToolSpec, create_list_tool, handle_api_errors

BOND_REDEMPTION = ListToolSpec(
    endpoint="/exchangeReport/BFI61U",
    name="get_central_depository_bond_redemption",
    summary="查詢中央登錄公債補息資料表。",
    label="中央登錄公債補息資料",
    empty_data_type="中央登錄公債補息",
    formatter=create_simple_list_formatter("Name", "Code", "StartingDate"),
)


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register other tools with the MCP instance."""
    
    # Use injected client or fallback to singleton
    _client = client or TWSEAPIClient.get_instance()
    
    create_list_tool(mcp, BOND_REDEMPTION, _client)

    @mcp.tool
    @handle_api_errors()
    def get_market_holiday_schedule() -> str:
        """查詢有價證券集中交易市場開（休）市日期：全年的休市日（國定假日等）與說明。"""
        data = _client.fetch_data("/holidaySchedule/holidaySchedule")
        if not data:
            return MSG_NO_DATA.format(data_type="有價證券集中交易市場開（休）市日期")
        
        def formatter(item):
            name = item.get("Name", "N/A")
            date = item.get("Date", "N/A")
            weekday = item.get("Weekday", "N/A")
            description = item.get("Description", "N/A")
            return f"- {date} ({weekday}) {name}: {description}\n"
        
        # 一年約 30 筆，全部列出：這支工具沒有分頁參數
        return format_list_response(data, "有價證券集中交易市場開（休）市日期", formatter, limit=len(data))