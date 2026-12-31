"""TAIFEX annual and monthly trading volume statistics."""

from typing import Optional
from fastmcp import FastMCP
from utils import TWSEAPIClient, plain
from toolkit import handle_api_errors
from sources.taifex.openapi import Market, annual_volumes, monthly_statistics

MARKETS = {"futures": "期貨", "options": "選擇權"}  # Market


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_annual_trading_volume(contract: str = "") -> str:
        """查詢各期貨商品年成交量統計，包含年度總成交量、交易日數及平均日成交量。
        可用於長期趨勢分析與商品流動性比較。
        留空 contract 則顯示全部商品。

        回傳：各商品年度成交量、交易日數、平均每日成交量

        Args:
            contract: 期貨契約代碼，例如 TX、MTX。留空則顯示全部。
        """
        volumes = annual_volumes(_client)
        if not volumes:
            return "查無年成交量統計資料"
        contract = contract.strip().upper()
        if contract:
            matches = [v for v in volumes if v.contract == contract]
            if not matches:
                return f"查無契約 {contract}。可用代碼：{', '.join(sorted({v.contract for v in volumes}))}"
            volumes = matches
        return "\n".join([f"【各期貨商品年成交量統計】（共 {len(volumes)} 筆）\n"] + [
            f"[{v.year}] {v.contract}（{v.name}）\n"
            f"  年成交量:{plain(v.volume)}  交易日數:{plain(v.trading_days)}  平均日成交量:{plain(v.daily_average)}"
            for v in volumes])

    @mcp.tool
    @handle_api_errors()
    def get_monthly_trading_statistics(market: Market = "futures") -> str:
        """查詢期貨或選擇權市場上個月的交易人結構統計，依商品類別（股價指數、股票、商品、匯率）分類，
        顯示各類型交易人（自然人／散戶、期貨自營商、證券自營商、投信、外資及陸資、期貨經理及信託基金、
        其他機構投資人）的買賣量與月底未平倉量。

        回傳：各商品類別的月統計交易量，依交易人別細分

        Args:
            market: futures（期貨，預設）或 options（選擇權）
        """
        statistics = monthly_statistics(_client, market)
        if not statistics:
            return f"查無{MARKETS[market]}月統計資料"
        lines = [f"【{MARKETS[market]}市場月統計】（共 {len(statistics)} 筆）\n"]
        for s in statistics:
            lines.append(f"▶ [{s.month}] {s.product}  總成交量:{plain(s.total)}  月底未平倉:{plain(s.open_interest)}")
            lines += [f"  {i.investor}: 買 {plain(i.buy)} / 賣 {plain(i.sell)}" for i in s.investors]
        return "\n".join(lines)
