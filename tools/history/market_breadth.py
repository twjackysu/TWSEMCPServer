"""How the listed market as a whole traded on one day: securities up and down (MI_INDEX type=MS, through
``sources.twse.mi_index``) and the running totals of orders and trades (MI_5MINS, ``sources.twse.mi_5mins``)."""

from fastmcp import FastMCP

from sources.twse.mi_5mins import RunningTotals, order_statistics
from sources.twse.mi_index import Breadth, market_breadth
from toolkit import Limit, TradingDate, handle_api_errors
from utils import TWSEAPIClient, printed


def format_breadth(b: Breadth) -> str:
    return (f"{b.scope}：上漲 {printed(b.up)}（漲停 {printed(b.limit_up)}）| 下跌 {printed(b.down)}（跌停 {printed(b.limit_down)}）| "
            f"持平 {printed(b.unchanged)} | 未成交 {printed(b.untraded)} | 無比價 {printed(b.incomparable)}")


def format_totals(t: RunningTotals) -> str:
    return (f"{t.time} | 委買 {printed(t.bid_orders)} 筆 {printed(t.bid_volume)} 張 | 委賣 {printed(t.ask_orders)} 筆 "
            f"{printed(t.ask_volume)} 張 | 成交 {printed(t.transactions)} 筆 {printed(t.volume)} 張 {printed(t.value_millions)} 百萬元")


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    """Register the whole-market daily statistics."""
    @mcp.tool
    @handle_api_errors()
    def get_market_gain_loss_statistics(date: TradingDate = "") -> str:
        """查詢集中市場（上市）漲跌家數、漲停與跌停家數（漲跌證券數統計，market breadth）：
        預設最新交易日，可查過去任意交易日（2011 年 8 月起）。

        回傳：整體市場（含基金、權證等）與股票各自的上漲、漲停、下跌、跌停、持平、未成交、無比價家數

        Args:
            date: 查詢日期 西元 YYYYMMDD（選填，留空＝最新交易日）
        """
        day = market_breadth(client, date)
        if day is None:
            return f"查無 {date or '最新交易日'} 的漲跌證券數統計，請確認該日期為交易日（證交所自 2011 年 8 月起公布）"
        return "\n".join([f"【{day.date} 集中市場漲跌證券數統計】（單位：家）\n", *map(format_breadth, day.scopes)])

    @mcp.tool
    @handle_api_errors()
    def get_market_order_statistics(date: TradingDate = "", limit: Limit = 20) -> str:
        """查詢集中市場（上市）每 5 秒委託成交統計：全市場開盤以來累計的委託買進、委託賣出與成交筆數、數量、金額，
        可看委買委賣力道。證交所收盤後公布，不是盤中即時資料；盤中即時股價請用 get_realtime_quote。
        預設最新交易日，可查過去任意交易日。

        回傳：該日最後幾筆（最後一筆即全日合計），不含零股、鉅額與盤後定價交易

        Args:
            date: 查詢日期 西元 YYYYMMDD（選填，留空＝最新交易日）
            limit: 從收盤往回顯示幾筆（預設 20；每筆間隔 5 秒，2014 年底以前較長）
        """
        day = order_statistics(client, date)
        if day is None:
            return f"查無 {date or '最新交易日'} 的每 5 秒委託成交統計，請確認該日期為交易日（非假日或週末）"
        latest = day.rows[-limit:]
        return "\n".join([f"【{day.date} 每 5 秒委託成交統計】（累計值，共 {printed(len(day.rows))} 筆，顯示最後 {len(latest)} 筆）\n",
                          *map(format_totals, latest)])
