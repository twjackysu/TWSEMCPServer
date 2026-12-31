"""TAIFEX margin requirements for index futures/options and stock futures."""

from typing import Optional
from fastmcp import FastMCP
from utils import TWSEAPIClient, plain
from toolkit import StockCode, handle_api_errors
from sources.taifex.openapi import index_margins, stock_futures_margins


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_index_futures_margin(contract: str = "") -> str:
        """查詢股價指數類期貨與選擇權保證金一覽表，包含結算保證金、維持保證金、原始保證金。
        留空 contract 則顯示全部商品。

        回傳：各指數期貨／選擇權商品的結算、維持、原始保證金金額（元）

        Args:
            contract: 商品名稱（中文），例如「臺股期貨」。留空則顯示全部。
        """
        margins = index_margins(_client)
        if not margins:
            return "查無股價指數類保證金資料"
        day = margins[0].date
        if contract:
            matches = [m for m in margins if contract in m.product]
            if not matches:
                return f"查無「{contract}」。可用商品：\n" + "\n".join(sorted(m.product for m in margins))
            margins = matches
        return "\n".join([f"【股價指數類保證金一覽】{day}\n"] + [
            f"▶ {m.product}\n"
            f"  結算保證金: {plain(m.clearing)} 元\n"
            f"  維持保證金: {plain(m.maintenance)} 元\n"
            f"  原始保證金: {plain(m.initial)} 元"
            for m in margins])

    @mcp.tool
    @handle_api_errors()
    def get_stock_futures_margin(stock_code: StockCode = "") -> str:
        """查詢股票期貨保證金一覽表，顯示各股票期貨的保證金率及分組級距。
        留空 stock_code 則顯示全部；可輸入股票代號（如 2330）或期貨契約代碼（如 CDF）。

        回傳：各股票期貨的級距分組、結算、維持、原始保證金率

        Args:
            stock_code: 股票代號（如 2330）或期貨契約代碼（如 CAF）。留空則顯示全部。
        """
        margins = stock_futures_margins(_client)
        if not margins:
            return "查無股票期貨保證金資料"
        day = margins[0].date
        if stock_code:
            margins = [m for m in margins if stock_code in (m.stock_code, m.contract)]
            if not margins:
                return f"查無股票代號或契約代碼「{stock_code}」的股票期貨保證金資料"
        return "\n".join([f"【股票期貨保證金一覽】{day}（共 {len(margins)} 筆）\n"] + [
            f"▶ {m.contract}（{m.stock_code} {m.name}）{m.group}\n"
            f"  結算保證金率: {m.clearing_rate}  維持: {m.maintenance_rate}  原始: {m.initial_rate}"
            for m in margins])
