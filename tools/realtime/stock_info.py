"""Real-time stock quote tool from mis.twse.com.tw."""

from typing import List, Optional
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from sources.twse.mis_quotes import Quote, realtime_quotes
from utils import TWSEAPIClient, plain
from toolkit import StockCode, handle_api_errors

MARKETS = {"tse": "上市", "otc": "上櫃"}


def format_quote(q: Quote) -> List[str]:
    change = ""
    if q.price is not None and q.previous_close:
        points = q.price - q.previous_close
        change = f" | 漲跌: {points:+.2f} ({points / q.previous_close * 100:+.2f}%)"
    lines = [
        f"{q.code} {q.name} [{MARKETS.get(q.market, q.market)}] | "
        f"成交: {plain(q.price)} | 開: {plain(q.open)} | 高: {plain(q.high)} | 低: {plain(q.low)} | "
        f"昨收: {plain(q.previous_close)} | 量: {plain(q.volume)}張{change} | "
        f"漲停: {plain(q.limit_up)} | 跌停: {plain(q.limit_down)} | {q.date or '-'} {q.time or '-'}"
    ]
    for label, levels in (("賣五檔", q.asks), ("買五檔", q.bids)):
        if levels:
            lines.append(f"  {label}: " + " / ".join(f"{plain(price)}({plain(volume)}張)" for price, volume in levels))
    return lines


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register real-time quote tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_realtime_quote(stock_nos: List[StockCode]) -> str:
        """查詢台灣股票盤中即時報價（目前股價），支援同時查詢多支股票。
        上市股與上櫃股皆可查，系統自動判斷市場。
        盤後回傳最後成交價。

        回傳：每支股票的即時報價：代號、名稱、成交價、開盤、最高、最低、昨收、成交量、漲跌、漲跌幅、
        漲跌停價、最佳五檔買賣價量、時間

        Args:
            stock_nos: 股票代號列表，例如 ["2330", "0050", "2317"]
        """
        codes = [code for code in dict.fromkeys(stock_nos) if code]
        if not codes:
            raise ToolError("請提供至少一個股票代號")

        # MIS 要在代號前標明市場：先全部當上市查，沒有報價的再當上櫃查
        quotes = realtime_quotes(_client, "tse", codes)
        found = {q.code for q in quotes if q.price is not None or q.previous_close is not None}
        rest = [code for code in codes if code not in found]
        if rest:
            quotes += realtime_quotes(_client, "otc", rest)
        if not quotes:
            return f"查無 {', '.join(codes)} 的即時報價資料"

        lines = [f"【即時報價】（共 {len(quotes)} 支）\n"]
        for q in quotes:
            lines += format_quote(q)
        missing = [code for code in codes if code not in {q.code for q in quotes}]
        if missing:
            lines.append(f"\n查無：{'、'.join(missing)}")
        return "\n".join(lines)
