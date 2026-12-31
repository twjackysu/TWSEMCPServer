"""Treasury-stock buybacks (庫藏股買回) and endorsements/guarantees & fund lending
(背書保證與資金貸放餘額) from the legacy MOPS pages ajax_t35sc09 / ajax_t05st11.

Neither has an OpenAPI counterpart among our tools. Read through ``sources.mops.t35sc09`` and
``sources.mops.t05st11``; the lending page's tables are printed as published.
"""

from datetime import datetime, timedelta

from fastmcp import FastMCP

from sources.mops.t05st11 import Table, lending_and_guarantees
from sources.mops.t35sc09 import Buyback, treasury_buybacks
from toolkit import Limit, Month, Offset, StockCode, TradingDate, Year, format_stock_list, handle_api_errors
from utils import DEFAULT_DISPLAY_LIMIT, TWSEAPIClient, printed
from utils.date_helper import check_order, taipei_today
from utils.mops import MARKETS, Market, report_month

BUYBACK_PURPOSES = {"1": "轉讓股份予員工", "2": "股權轉換", "3": "維護公司信用及股東權益"}
DEFAULT_BUYBACK_DAYS = 90


def format_buyback(b: Buyback) -> str:
    purpose = BUYBACK_PURPOSES.get(b.purpose, b.purpose)
    # 「是否執行完畢」Y 代表本次買回程序已結束（可能未買足，原因在最後一欄），照原文呈現
    done = f"是否執行完畢:{b.completed or '-'}"
    result = ""
    if b.bought_shares is not None:
        result = (f" | 已買回:{printed(b.bought_shares)}股（佔預定 {printed(b.pct_of_planned, '')}%，"
                  f"佔已發行 {printed(b.pct_of_issued, '')}%） 金額:{printed(b.bought_amount, '')} "
                  f"均價:{printed(b.average_price, '')}"
                  + (f" | 未完畢原因:{b.unfinished_reason}" if b.unfinished_reason else ""))
    return (
        f"{b.code} {b.name} | 決議:{b.resolution_date} | 目的:{purpose} | 上限:{printed(b.amount_cap, '')}元 | "
        f"預定:{printed(b.planned_shares, '')}股 @{printed(b.price_low, '')}～{printed(b.price_high, '')} | "
        f"期間:{b.period_start}～{b.period_end} | {done}{result}"
    )


def format_tables(tables: list[Table]) -> str:
    """Tables as published: a caption or note (one cell per row) on one line, any other table row by row."""
    lines = []
    for table in tables:
        if all(len(row) <= 1 for row in table):
            lines.append(" ".join(cell for row in table for cell in row if cell))
        else:
            lines += ["", *(" | ".join(cell for cell in row if cell) for row in table)]
    return "\n".join(lines).strip()


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    @mcp.tool
    @handle_api_errors()
    def get_treasury_stock_buybacks(start_date: TradingDate = "", end_date: TradingDate = "", market: Market = "sii",
                                    code: StockCode = "", limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢公司買回自己公司股份（庫藏股）彙總：董事會決議日、買回目的、預定股數、價格區間、
        買回期間與執行結果（已買回股數、平均價格、執行率）。預設近 90 天內決議的案件。

        回傳：每筆庫藏股案件的公司、決議日、目的、金額上限、預定買回股數、價格區間、買回期間、
        是否執行完畢、已買回股數與金額、平均每股價格、佔預定股數與已發行股數比例

        Args:
            start_date: 董事會決議日期起 西元 YYYYMMDD（選填，預設 end_date 的 90 天前）
            end_date: 董事會決議日期迄 西元 YYYYMMDD（選填，預設今天）
            market: sii＝上市（預設）、otc＝上櫃、rotc＝興櫃、pub＝公開發行
            code: 股票代號（選填）
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        end = end_date or f"{taipei_today():%Y%m%d}"
        start = start_date or f"{datetime.strptime(end, '%Y%m%d') - timedelta(days=DEFAULT_BUYBACK_DAYS):%Y%m%d}"
        check_order(start, end)

        period = f"{start}～{end} {MARKETS[market]}公司庫藏股買回"
        return format_stock_list(treasury_buybacks(client, market, start, end) or [], period, format_buyback, limit, offset,
                                 stock_no=code, name="", data_type=f"{period}資料")

    @mcp.tool
    @handle_api_errors()
    def get_company_lending_and_guarantees(code: StockCode, year: Year = "", month: Month = "") -> str:
        """查詢公司背書保證與資金貸與餘額（公開資訊觀測站）：預設最新月份，也可查過去月份。
        用於評估公司（含子公司）對外資金貸放與背書保證的風險曝險，含對大陸地區背書保證。

        回傳：本公司及子公司的資金貸放餘額（本月、上月、最高限額）、背書保證（本月增減、累計餘額、
        最高額度）、母子公司間背書保證、對大陸地區背書保證（單位：新台幣仟元）

        Args:
            code: 股票代號，例如 "2317"
            year: 年度，西元或民國（選填；與 month 同時留空＝最新月份）
            month: 月份 1～12（選填）
        """
        tables = lending_and_guarantees(client, code, report_month(year, month))
        if tables is None:
            return f"查無 {code} 的背書保證與資金貸放資料（該月份可能尚未申報，或代號有誤）"
        return "【背書保證與資金貸放餘額】\n" + format_tables(tables)
