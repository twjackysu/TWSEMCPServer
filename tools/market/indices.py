"""Market index history tools (TWSE OpenAPI indicesReport). Daily closes of every index,
incl. sector indices, are served by get_market_index_info in
tools/history/exright_day_trading_indices.py."""

from fastmcp import FastMCP

from toolkit import handle_api_errors
from utils import MSG_NO_DATA, TWSEAPIClient, TWSEDataItem, format_list_response, format_records_or_no_data


def _format_island_index(i: TWSEDataItem) -> str:
    return (f"- {i['Date']}: 寶島股價指數 {i.get('FormosaIndex', 'N/A')}（{i.get('Change', 'N/A')}）| "
            f"報酬指數 {i.get('FormosaTotalReturnIndex', 'N/A')} | 上市上櫃成交金額 {i.get('TradeValue', 'N/A')} 元\n")


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    """Register market indices tools with the MCP instance."""

    @mcp.tool
    @handle_api_errors()
    def get_taiwan_island_index_history() -> str:
        """查詢寶島股價指數（上市上櫃跨市場指數）歷史資料：當月每日的收盤指數、漲跌點數、報酬指數，
        以及上市上櫃合計成交金額。"""
        days: dict[str, TWSEDataItem] = {}
        for endpoint in ("/indicesReport/FRMSA", "/exchangeReport/MI_INDEX4"):  # both hold the same days
            for row in client.fetch_data(endpoint):
                days.setdefault(row["Date"], {}).update(row)
        if not days:
            return MSG_NO_DATA.format(data_type="寶島股價指數歷史")
        return format_list_response([days[day] for day in sorted(days)], "寶島股價指數歷史資料", _format_island_index)

    @mcp.tool
    @handle_api_errors()
    def get_taiwan_50_index_history() -> str:
        """查詢臺灣50指數歷史資料。"""
        data = client.fetch_latest_market_data("/indicesReport/TAI50I", count=20)
        return format_records_or_no_data(data, "臺灣50指數歷史")

    @mcp.tool
    @handle_api_errors()
    def get_taiwan_total_return_index() -> str:
        """查詢發行量加權股價報酬指數。"""
        data = client.fetch_latest_market_data("/indicesReport/MFI94U", count=20)
        return format_records_or_no_data(data, "發行量加權股價報酬指數")
