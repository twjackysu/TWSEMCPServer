"""Warrants related tools for Taiwan Stock Exchange MCP server."""

from fastmcp import FastMCP

from toolkit import Limit, Offset, StockCode, dated, handle_api_errors, with_values
from utils import (
    DEFAULT_DISPLAY_LIMIT,
    TWSEAPIClient,
    format_code_records,
    format_list_response,
    format_records_or_no_data,
)


def _format_warrant_summary(item) -> str:
    """One-line summary of a warrant, omitting the verbose 備註 changelog."""
    return (
        f"- {item.get('權證代號', 'N/A')} {item.get('權證簡稱', 'N/A')}"
        f" | {item.get('權證類型', 'N/A')}/{item.get('類別', 'N/A')}"
        f" | 標的: {item.get('標的證券/指數', 'N/A')}"
        f" | 最新履約價: {item.get('最新履約價格(元)/履約指數', 'N/A')}"
        f" | 最後交易日: {item.get('最後交易日', 'N/A')}\n"
    )


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    @mcp.tool
    @handle_api_errors()
    def get_warrant_basic_info(code: StockCode = "", limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上市權證基本資料彙總表。

        Args:
            code: 權證代號（選填）。若指定則只回傳該權證資料。
            limit: 未指定 code 時的回傳筆數上限（預設 50）
            offset: 未指定 code 時跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        if code:
            return format_code_records(client.fetch_company_data("/opendata/t187ap37_L", code), code, "上市權證基本資料")

        # 5 萬檔權證，全數展開約 48 MB，必須分頁，也只解析這一頁（fetch_rows）。清單模式另外省略「備註」——
        # 該欄位是逐筆的增額/註銷流水帳，單筆可逾千字，佔了輸出的絕大部分。
        # 指定 code 時仍回傳完整欄位。
        rows = client.fetch_rows("/opendata/t187ap37_L")
        return format_list_response(rows, dated("上市權證基本資料", rows[:1]), _format_warrant_summary, limit, offset)

    @mcp.tool
    @handle_api_errors()
    def get_warrant_daily_trading(code: StockCode = "", limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上市認購(售)權證每日成交資料檔。

        Args:
            code: 權證代號（選填）。若指定則只回傳該權證成交資料。
            limit: 未指定 code 時的回傳筆數上限（預設 50）
            offset: 未指定 code 時跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        if code:
            return format_code_records(client.fetch_company_data("/opendata/t187ap42_L", code), code, "上市權證每日成交資料")

        data = client.fetch_rows("/opendata/t187ap42_L")
        return format_list_response(data, "上市權證每日成交資料", limit=limit, offset=offset)

    @mcp.tool
    @handle_api_errors()
    def get_warrant_trader_count() -> str:
        """查詢上市認購(售)權證交易人數檔。"""
        data = client.fetch_data("/opendata/t187ap43_L")
        # The feed can hold one row with both columns blank (seen 2026-12-31)
        return format_records_or_no_data(with_values("日期", "人數")(data), "上市權證交易人數")

    @mcp.tool
    @handle_api_errors()
    def get_warrant_yearly_issuance_statistics(limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上市認購(售)權證年度發行量概況統計表。

        Args:
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        data = client.fetch_rows("/opendata/t187ap36_L")
        return format_list_response(data, "上市權證年度發行量統計", limit=limit, offset=offset)
