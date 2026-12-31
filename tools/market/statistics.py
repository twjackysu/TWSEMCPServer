"""Market statistics tools."""

from fastmcp import FastMCP

from toolkit import Limit, handle_api_errors
from utils import MSG_NO_DATA, TWSEAPIClient

# MI_5MINS's cumulative figures, in the order shown.
CUMULATIVE_FIELDS = {
    "累計委買筆數": "AccBidOrders",
    "累計委買數量": "AccBidVolume",
    "累計委賣筆數": "AccAskOrders",
    "累計委賣數量": "AccAskVolume",
    "累計成交筆數": "AccTransaction",
    "累計成交數量": "AccTradeVolume",
    "累計成交金額(百萬)": "AccTradeValue",
}


def register_tools(mcp: FastMCP, client: TWSEAPIClient | None = None) -> None:
    """Register market statistics tools with the MCP instance."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_real_time_trading_stats(limit: Limit = 20) -> str:
        """查詢每5秒委託成交統計。

        回傳最新的5秒交易統計，包含累計買賣委託單數、委託量、成交筆數、成交量、成交值。

        Args:
            limit: 顯示最新幾筆（預設 20，從最新時間往回計算）
        """
        data = _client.fetch_data("/exchangeReport/MI_5MINS")
        if not data:
            return MSG_NO_DATA.format(data_type="每5秒委託成交統計")

        latest = data[-limit:]
        blocks = [f"最新5秒委託成交統計 (共 {len(data)} 筆，顯示最新 {len(latest)} 筆):"]
        for item in latest:
            blocks.append("\n".join([f"時間: {item.get('Time', 'N/A')}",
                                     *(f"  {label}: {item.get(field, 'N/A')}" for label, field in CUMULATIVE_FIELDS.items())]))
        return "\n\n".join(blocks)
