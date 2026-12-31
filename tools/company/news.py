"""News and major announcements related tools for Taiwan Stock Exchange MCP server."""

from typing import Annotated, Optional
from fastmcp import FastMCP
from pydantic import Field
from utils import TWSEAPIClient, format_multiple_records, format_records_or_no_data
from toolkit import TradingDate, handle_api_errors
from utils.date_helper import month_bounds, roc_date, taipei_today


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    # Use injected client or fallback to singleton
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_twse_news(start_date: TradingDate = "", end_date: TradingDate = "") -> str:
        """查詢證交所新聞。

        Args:
            start_date: 起始日期（格式 西元 YYYYMMDD），預設為 end_date 當月（都留空則為本月）第一天
            end_date: 結束日期（格式 西元 YYYYMMDD），預設為 start_date 當月（都留空則為本月）最後一天
        """
        first, last = month_bounds(start_date or end_date or f"{taipei_today():%Y%m%d}")
        start, end = start_date or first, end_date or last
        # 新聞清單的 Date 是民國 1150930，固定七碼，字串比較即時間先後
        roc_start, roc_end = roc_date(start, sep=""), roc_date(end, sep="")
        news = [n for n in _client.fetch_data("/news/newsList") if roc_start <= str(n.get("Date", "")) <= roc_end]
        return format_multiple_records(news) if news else f"查無 {start}～{end} 的證交所新聞"

    @mcp.tool
    @handle_api_errors()
    def get_twse_events(top: Annotated[int, Field(ge=0)] = 10) -> str:
        """查詢證交所活動訊息。

        Args:
            top: 回傳筆數上限（預設10），填0則回傳全部。
        """
        events = _client.fetch_data("/news/eventList")
        return format_records_or_no_data(events[:top] if top else events, "證交所活動訊息")
