"""OTC trading warning and disposal stocks from TPEx openapi."""

from typing import Optional
from fastmcp import FastMCP
from utils import TWSEAPIClient, plain
from toolkit import StockCode, handle_api_errors
from sources.tpex.openapi import otc_disposals, otc_warnings


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register OTC trading warning and disposal tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_otc_warning_stocks(stock_no: StockCode = "") -> str:
        """查詢上櫃注意股票，列出當前被列為交易注意的上櫃股票及其警示原因。
        可指定股票代號查詢特定股票是否在注意名單。

        回傳：注意股票代號、名稱、注意事由、收盤價、本益比

        Args:
            stock_no: 股票代號（選填），若指定則只回傳該股票資料
        """
        stocks = otc_warnings(_client)
        if not stocks:
            return "目前無上櫃注意股票資料"
        if stock_no:
            stocks = [s for s in stocks if s.code == stock_no]
            if not stocks:
                return f"上櫃股票代號 {stock_no} 目前不在注意名單"
        return "\n".join([f"【上櫃注意股票】（共 {len(stocks)} 筆）\n"] + [
            f"{s.code} {s.name} | 收盤: {plain(s.close)} | 本益比: {plain(s.pe)} | 注意事由: {s.reason}" for s in stocks])

    @mcp.tool
    @handle_api_errors()
    def get_otc_disposal_stocks(stock_no: StockCode = "") -> str:
        """查詢上櫃處置股票，列出當前被列為交易處置的上櫃股票、處置期間及原因。
        可指定股票代號查詢特定股票是否在處置名單，並取得完整的處置措施（分盤撮合、預收款券等）。

        回傳：處置股票代號、名稱、處置期間、處置原因；指定 stock_no 時另附處置公告全文

        Args:
            stock_no: 股票代號（選填），若指定則只回傳該股票資料
        """
        stocks = otc_disposals(_client)
        if not stocks:
            return "目前無上櫃處置股票資料"
        if stock_no:
            stocks = [s for s in stocks if s.code == stock_no]
            if not stocks:
                return f"上櫃股票代號 {stock_no} 目前不在處置名單"
        lines = [f"【上櫃處置股票】（共 {len(stocks)} 筆）\n"]
        for s in stocks:
            lines.append(f"{s.code} {s.name} | 處置期間: {s.period} | 原因: {s.reason}")
            if stock_no:
                lines.append(f"  {s.condition}")
        return "\n".join(lines)
