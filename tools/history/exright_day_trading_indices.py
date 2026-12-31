"""TWSE rwd endpoints: 除權除息計算結果 (TWT49U), 當日沖銷交易 (TWTB4U) and the full
價格／報酬指數 board incl. 類股指數 (MI_INDEX type=IND).

Each returns the latest trading day when ``date`` is omitted and any past date otherwise.
The day-trading and index tools replace OpenAPI versions (/exchangeReport/TWTB4U,
/exchangeReport/MI_INDEX) that only covered the latest day with fewer columns.
"""

from datetime import datetime
from typing import Literal

from fastmcp import FastMCP

from sources.twse.mi_index import IndexQuote, index_quotes
from sources.twse.twt49u import ExRightResult, exright_results
from sources.twse.twtb4u import DayTradingReport, DayTradingTarget, day_trading
from toolkit import Limit, Offset, RequiredTradingDate, StockCode, TradingDate, format_stock_list, handle_api_errors
from utils import DEFAULT_DISPLAY_LIMIT, TWSEAPIClient, printed
from utils.date_helper import check_order, roc_long


def _any(*patterns):
    return lambda name: any(p in name for p in patterns)


def _is_return(name: str) -> bool:
    return "報酬指數" in name


# 指數名稱 → 是否屬於該分類（沿用原 OpenAPI 版 get_market_index_info 的分類規則）
IndexCategory = Literal["major", "sector", "esg", "leverage", "return", "thematic", "dividend", "all"]  # INDEX_CATEGORIES
INDEX_CATEGORIES = {
    "major": lambda n: (_any("發行量加權", "寶島", "臺灣50", "中型", "小型", "未含", "公司治理", "高股息")(n)
                        and not _any("類指數", "報酬指數", "兩倍", "反向", "槓桿")(n)),
    "sector": lambda n: "類指數" in n and not _is_return(n),
    "esg": _any("ESG", "永續", "公司治理", "社會責任", "環境", "綠能", "低碳", "友善"),
    "leverage": _any("兩倍", "反向", "槓桿"),
    "return": _is_return,
    "thematic": lambda n: _any("AI", "5G", "生技", "電動車", "綠能", "半導體", "科技", "創新")(n) and not _is_return(n),
    "dividend": lambda n: _any("高股息", "高息", "股息", "股利", "優息", "存股")(n) and not _is_return(n),
    "all": lambda n: True,
}


def format_exright(r: ExRightResult) -> str:
    return (
        f"{roc_long(r.day)} | {r.code} {r.name} | {r.kind} | "
        f"前收:{printed(r.close_before)} 參考價:{printed(r.reference)} 權值+息值:{printed(r.rights_and_dividend)} | "
        f"漲停:{printed(r.limit_up)} 跌停:{printed(r.limit_down)} 競價基準:{printed(r.opening_reference)} "
        f"減除股利參考價:{printed(r.ex_dividend_reference)} | 每股淨值:{r.nav_per_share} 每股盈餘:{r.eps}"
    )


def format_day_trading(report: DayTradingReport) -> str:
    """What stands above the stock list: the market's totals, and whether the day's figures are out yet."""
    text = ""
    if (s := report.summary) is not None:
        text = (
            f"全市場當沖: 成交股數 {printed(s.volume)}（占 {printed(s.volume_pct)}%）| "
            f"買進金額 {printed(s.buy_value)}（占 {printed(s.buy_pct)}%）| "
            f"賣出金額 {printed(s.sell_value)}（占 {printed(s.sell_pct)}%）\n"
        )
    # 證交所於交易日晚間才公布量值；在那之前當天的個股表只有「代號、名稱、註記」三格
    return text if report.published else text + "（當日當沖量值尚未公布，以下僅列可當沖標的）\n"


def format_target(t: DayTradingTarget, published: bool) -> str:
    flag = "（暫停先賣後買）" if t.sell_first_suspended else ""
    if not published:
        return f"{t.code} {t.name}{flag}"
    return (f"{t.code} {t.name}{flag} | 當沖股數:{printed(t.volume)} | 買進:{printed(t.buy_value)} | "
            f"賣出:{printed(t.sell_value)}")


def format_index(q: IndexQuote) -> str:
    # 漲跌點數不帶正負號（方向另成一欄），漲跌百分比本身已帶號
    return f"{q.name}: {printed(q.close)} | {q.direction}{printed(q.change_points)} ({printed(q.change_pct)}%)"


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    """Register TWSE ex-rights / day-trading / index history tools."""
    @mcp.tool
    @handle_api_errors()
    def get_exright_results_history(start_date: RequiredTradingDate, end_date: RequiredTradingDate, stock_no: StockCode = "",
                                    limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上市股票「已除權息」的計算結果歷史：除權息前收盤價、參考價、權值+息值。
        與 get_dividend_rights_schedule（未來除權息預告）不同，這是實際除權、除息當日的結果，
        可用來還原權息股價、計算填權息（填息）。資料自民國 92 年起。

        回傳：每筆除權息的日期、代號、名稱、除權息前收盤價、除權息參考價、權值+息值、權/息、
        漲跌停價、開盤競價基準、減除股利參考價、最近一季每股淨值與每股盈餘

        Args:
            start_date: 起始日期，格式 西元 YYYYMMDD，例如 "20260101"
            end_date: 結束日期，格式 西元 YYYYMMDD，例如 "20260831"
            stock_no: 股票代號（選填），指定則只回傳該股票
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        check_order(start_date, end_date)
        start, end = (datetime.strptime(d, "%Y%m%d").date() for d in (start_date, end_date))
        report = exright_results(client, start, end)
        if not report.found:
            return f"查無 {start_date}～{end_date} 的除權除息計算結果（{report.stat}）"
        period = f"{start_date}～{end_date}"
        return format_stock_list(report.results, f"{period} 除權除息計算結果", format_exright, limit, offset,
                                 stock_no=stock_no, name="", data_type=f"{period} 的除權除息計算結果")

    @mcp.tool
    @handle_api_errors()
    def get_daily_day_trading_targets(date: TradingDate = "", stock_no: StockCode = "", name: str = "",
                                      limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上市股票當日沖銷交易標的與統計：預設最新交易日，也可回溯任意過去交易日。
        含全市場當沖占比、每檔可當沖股票的「暫停先賣後買」註記、當沖成交股數與買賣金額。
        證交所於交易日晚間才公布當日量值（T+2 前仍可能修正），盤中查詢當天可能只有標的清單。

        回傳：全市場當沖成交股數與占比、買進/賣出金額與占比；各股票的暫停先賣後買註記、
        當沖成交股數、當沖買進/賣出成交金額

        Args:
            date: 查詢日期，格式 西元 YYYYMMDD，例如 "20260803"（選填，留空＝最新交易日）
            stock_no: 股票代號（選填）
            name: 股票名稱關鍵字（選填）
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        label = date or "最新交易日"
        report = day_trading(client, date)
        if report is None or (report.summary is None and not report.targets):
            return f"查無 {label} 的當日沖銷交易資料，請確認該日期為交易日（非假日或週末）"
        day = report.date or label

        return format_stock_list(report.targets, f"{day} 上市個股當日沖銷交易", lambda t: format_target(t, report.published),
                                 limit, offset, stock_no=stock_no, name=name, data_type=f"{day} 的當日沖銷交易標的",
                                 preface=format_day_trading(report))

    @mcp.tool
    @handle_api_errors()
    def get_market_index_info(date: TradingDate = "", category: IndexCategory = "major", keyword: str = "") -> str:
        """查詢證交所指數收盤行情：預設最新交易日，也可回溯任意過去交易日，適合比較類股強弱。
        涵蓋加權指數、類股指數（半導體類、金融保險類…）、主題指數（臺灣50、高股息…）與報酬指數。

        回傳：每個指數的收盤指數、漲跌點數、漲跌百分比，依「價格指數／報酬指數 ×
        證交所／跨市場／臺灣指數公司」分組

        Args:
            date: 查詢日期，格式 西元 YYYYMMDD，例如 "20260803"（選填，留空＝最新交易日）
            category: 指數分類：
                - "major": 主要市場指數（加權、寶島、臺灣50、中型100等，預設）
                - "sector": 產業類指數（半導體類、金融保險類等）
                - "esg": ESG永續、公司治理相關指數
                - "leverage": 槓桿及反向指數
                - "return": 報酬指數（含股息再投資）
                - "thematic": 主題指數（AI、5G、半導體、電動車等）
                - "dividend": 高股息相關指數
                - "all": 所有指數
            keyword: 指數名稱關鍵字（選填），例如 "半導體"；與 category 同時套用
        """
        matcher = INDEX_CATEGORIES[category]
        board = index_quotes(client, date)
        label = date or "最新交易日"
        if board is None:
            return f"查無 {label} 的指數資料，請確認該日期為交易日（非假日或週末）"

        lines = [f"【{board.date or label} 證交所指數收盤行情（{category}）】"]
        for table in board.tables:
            quotes = [q for q in table.quotes if matcher(q.name) and keyword in q.name]
            if quotes:
                lines += [f"\n〔{table.title}〕", *(format_index(q) for q in quotes)]
        if len(lines) == 1:
            cond = f"分類 {category}" + (f"、名稱包含「{keyword}」" if keyword else "")
            return f"查無 {label} 符合{cond}的指數"
        return "\n".join(lines)
