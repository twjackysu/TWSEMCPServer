"""Market trading tools for TWSE data."""

from typing import List, Optional
from fastmcp import FastMCP
from utils import (
    TWSEAPIClient,
    TWSEDataItem,
    MSG_NO_DATA,
    MSG_NO_MATCHING_DATA,
    Page,
    Paged,
    format_list_response,
    format_titled_list,
    DEFAULT_DISPLAY_LIMIT,
)
from toolkit import Limit, ListToolSpec, Offset, StockCode, create_list_tool, handle_api_errors, with_values


def _fmt_notice(i):
    return (
        f"{i.get('Number', 'N/A')}. {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')})\n"
        f"   公布次數: {i.get('NumberOfAnnouncement', 'N/A')} | 日期: {i.get('Date', 'N/A')}\n"
        f"   收盤價: {i.get('ClosingPrice', 'N/A')} | 本益比: {i.get('PE', 'N/A')}\n"
        f"   注意事項: {i.get('TradingInfoForAttention', 'N/A')}\n\n"
    )


# Simple list tools that follow: fetch → optional name filter → paginate.
SIMPLE_LIST_TOOLS: List[ListToolSpec] = [
    ListToolSpec(
        endpoint="/exchangeReport/TWT88U", name="get_stocks_no_price_change_first_five_days",
        summary="查詢上市個股首五日無漲跌幅。",
        label="上市個股首五日無漲跌幅資料", empty_data_type="上市個股首五日無漲跌幅",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): 承銷價 {i.get('PriceUnderwritten', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/Announcement/BFZFZU_T", name="get_financial_program_abnormal_recommendations",
        summary="查詢投資理財節目異常推介個股。",
        label="投資理財節目異常推介個股資料", empty_data_type="投資理財節目異常推介個股",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): {i.get('Number', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/TWTBAU1", name="get_suspended_day_trading_announcement",
        summary="查詢集中市場暫停先賣後買當日沖銷交易標的預告表。",
        label="集中市場暫停先賣後買當日沖銷交易標的預告表資料", empty_data_type="集中市場暫停先賣後買當日沖銷交易標的預告表",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): 暫停日期 {i.get('StartDate', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/TWTBAU2", name="get_suspended_day_trading_history",
        summary="查詢集中市場暫停先賣後買當日沖銷交易歷史查詢。",
        label="集中市場暫停先賣後買當日沖銷交易歷史資料", empty_data_type="集中市場暫停先賣後買當日沖銷交易歷史",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): 暫停日期 {i.get('StartDate', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/MI_INDEX4", name="get_cross_market_trading_info",
        summary="查詢每日上市上櫃跨市場成交資訊。",
        label="每日上市上櫃跨市場成交資訊", empty_data_type="每日上市上櫃跨市場成交資訊",
        formatter=lambda i: f"- {i.get('Date', 'N/A')}: 台灣指數 {i.get('FormosaIndex', 'N/A')} ({i.get('Change', 'N/A')}) 成交金額 {i.get('TradeValue', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/TWT53U", name="get_odd_lot_trading_quotes",
        summary="查詢集中市場零股交易行情單。",
        label="集中市場零股交易行情單資料", empty_data_type="集中市場零股交易行情單",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): 成交價 {i.get('TradePrice', 'N/A')}, 成交量 {i.get('TradeVolume', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/TWTAWU", name="get_suspended_trading_stocks",
        summary="查詢集中市場暫停交易證券。",
        label="集中市場暫停交易證券資料", empty_data_type="集中市場暫停交易證券",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): 停止 {i.get('TradingHaltDate', 'N/A')}, 恢復 {i.get('TradingResumptionDate', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/BFI84U", name="get_margin_loan_restrictions_announcement",
        summary="查詢集中市場停資停券預告表。",
        label="集中市場停資停券預告表資料", empty_data_type="集中市場停資停券預告表",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): {i.get('Reason', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/block/BFIAUU_d", name="get_block_trades_daily",
        summary="查詢集中市場鉅額交易日成交量值統計。",
        label="集中市場鉅額交易日成交量值統計資料", empty_data_type="集中市場鉅額交易日成交量值統計",
        formatter=lambda i: f"- {i.get('Date', 'N/A')}: 成交量 {i.get('TradeVolume', 'N/A')}, 總成交金額 {i.get('TradeValue', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/block/BFIAUU_m", name="get_block_trades_monthly",
        summary="查詢集中市場鉅額交易月成交量值統計。",
        label="集中市場鉅額交易月成交量值統計資料", empty_data_type="集中市場鉅額交易月成交量值統計",
        formatter=lambda i: f"- {i.get('Month', 'N/A')}: 成交量 {i.get('TradeVolume', 'N/A')}, 總成交金額 {i.get('TradeValue', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/block/BFIAUU_y", name="get_block_trades_yearly",
        summary="查詢集中市場鉅額交易年成交量值統計。",
        label="集中市場鉅額交易年成交量值統計資料", empty_data_type="集中市場鉅額交易年成交量值統計",
        formatter=lambda i: f"- {i.get('Month', 'N/A')}: 成交量 {i.get('TradeVolume', 'N/A')}, 總成交金額 {i.get('TradeValue', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/STOCK_FIRST", name="get_first_listed_foreign_stocks_daily",
        summary="查詢每日第一上市外國股票成交量值。",
        label="每日第一上市外國股票成交量值資料", empty_data_type="每日第一上市外國股票成交量值",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): 成交量 {i.get('TradeVolume', 'N/A')}, 成交金額 {i.get('TradeValue', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/TWT85U", name="get_securities_trading_changes",
        summary="查詢集中市場證券變更交易。",
        label="集中市場證券變更交易資料", empty_data_type="集中市場證券變更交易",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): {i.get('PeriodicCallAuctionTrading', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/exchangeReport/TWT84U", name="get_stock_price_changes",
        summary="查詢上市個股股價升降幅度。",
        label="上市個股股價升降幅度資料", empty_data_type="上市個股股價升降幅度",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): 漲停 {i.get('TodayLimitUp', 'N/A')}, 跌停 {i.get('TodayLimitDown', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/announcement/notetrans", name="get_abnormal_accumulated_notice_stocks",
        summary="查詢集中市場公布注意累計次數異常資訊。",
        label="集中市場公布注意累計次數異常資訊", empty_data_type="集中市場公布注意累計次數異常資訊",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        prepare=with_values("Code"),  # with nothing to announce the feed holds one blank row
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')})\n  符合注意標準: {i.get('RecentlyMetAttentionSecuritiesCriteria', 'N/A')}\n\n",
    ),
    ListToolSpec(
        endpoint="/announcement/notice", name="get_today_notice_stocks",
        summary="查詢集中市場當日公布注意股票。",
        label="集中市場當日公布注意股票資料", empty_data_type="集中市場當日公布注意股票",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        prepare=with_values("Code"),
        formatter=_fmt_notice,
    ),
]


def format_top_volume(i: TWSEDataItem) -> str:
    direction, change = i.get("Dir", ""), i.get("Change", "N/A")
    return (
        f"{i.get('Rank', 'N/A')}. {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')})\n"
        f"   成交量: {i.get('TradeVolume', 'N/A')} | 成交筆數: {i.get('Transaction', 'N/A')}\n"
        f"   收盤價: {i.get('ClosingPrice', 'N/A')} | 漲跌: {direction if change != 'N/A' else ''}{change}\n"
    )


def format_after_hours_stock(i: TWSEDataItem) -> str:
    """One stock's fixed-price session; a stock without trades has blank figures."""
    lines = [f"{i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}) 盤後定價交易資訊：\n", f"成交價: {i.get('TradePrice', 'N/A')}"]
    if i.get("TradeVolume"):
        lines += [f"成交量: {i['TradeVolume']}", f"成交金額: {i.get('TradeValue', 'N/A')}", f"成交筆數: {i.get('Transaction', 'N/A')}"]
    else:
        lines.append("狀態: 無成交")
    lines += [f"{label}: {i[field]}" for label, field in (("委買量", "BidVolume"), ("委賣量", "AskVolume")) if i.get(field)]
    return "\n".join(lines)


def format_after_hours_row(i: TWSEDataItem) -> str:
    return (f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')})\n"
            f"  成交價: {i.get('TradePrice', 'N/A')} | 成交量: {i.get('TradeVolume', 'N/A')} | 成交金額: {i.get('TradeValue', 'N/A')}\n")


def format_gain_loss(i: TWSEDataItem) -> str:
    return (
        f"【{i.get('類型', 'N/A')}】 日期: {i.get('出表日期', 'N/A')}\n"
        f"  上漲: {i.get('上漲', 'N/A')} 家 (漲停: {i.get('漲停', 'N/A')})\n"
        f"  下跌: {i.get('下跌', 'N/A')} 家 (跌停: {i.get('跌停', 'N/A')})\n"
        f"  持平: {i.get('持平', 'N/A')} 家\n"
        f"  未成交: {i.get('未成交', 'N/A')} 家\n"
        f"  無比價: {i.get('無比價', 'N/A')} 家"
    )


def format_lending_market(title: str, paged: Paged[TWSEDataItem], prefix: str) -> str:
    """One market's columns (``prefix`` TWSE / GRETAI) of the two-market lending table."""
    span = f"，{paged.span()}" if paged.span() else ""
    lines = [f"【{title}】（共 {paged.total} 筆{span}）"]
    lines += [f"- 股票代號 {i.get(prefix + 'Code', 'N/A')}: 可借券賣出股數 {i.get(prefix + 'AvailableVolume', 'N/A')}" for i in paged.rows]
    return "\n".join(lines + ([paged.more()] if paged.more() else [])) + "\n"


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register market trading tools with the MCP instance."""

    _client = client or TWSEAPIClient.get_instance()

    for spec in SIMPLE_LIST_TOOLS:
        create_list_tool(mcp, spec, client)

    # --- Tools with custom headers, branching, or multi-section output ---

    @mcp.tool
    @handle_api_errors()
    def get_top_20_volume_stocks(name: str = "", limit: Limit = 20, offset: Offset = 0) -> str:
        """查詢集中市場每日成交量前二十名證券。

        Args:
            name: 股票名稱關鍵字（選填）
            limit: 回傳筆數上限（預設 20）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        data = _client.fetch_data("/exchangeReport/MI_INDEX20")
        if not data:
            return MSG_NO_DATA.format(data_type="集中市場每日成交量前二十名證券")

        day = data[0].get("Date", "N/A")
        rows = [d for d in data if name in (d.get("Name") or "")]
        if not rows:
            return MSG_NO_MATCHING_DATA.format(data_type="集中市場每日成交量前二十名證券")
        return format_titled_list(rows, f"集中市場每日成交量前二十名證券 {day}", format_top_volume, limit, offset,
                                  data_type="集中市場每日成交量前二十名證券資料")

    @mcp.tool
    @handle_api_errors()
    def get_after_hours_trading(code: StockCode = "", limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢集中市場盤後定價交易。

        Args:
            code: 股票代號（選填，預設全部）
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        data = _client.fetch_data("/exchangeReport/BFT41U")
        if not data:
            return MSG_NO_DATA.format(data_type="集中市場盤後定價交易")

        if code:
            stock = next((item for item in data if item.get("Code") == code), None)
            return format_after_hours_stock(stock) if stock else f"查無股票代碼 {code} 的盤後定價交易資料。"

        traded = [item for item in data if item.get("TradeVolume")]
        if not traded:
            return "目前沒有盤後定價交易成交資料。"
        return format_list_response(traded, "集中市場盤後定價交易資料", format_after_hours_row, limit=limit, offset=offset)

    @mcp.tool
    @handle_api_errors()
    def get_market_gain_loss_statistics() -> str:
        """查詢集中市場漲跌證券數統計表。

        回傳資訊包含類型、上漲、漲停、下跌、跌停、持平、未成交、無比價家數。
        """
        data = _client.fetch_data("/opendata/twtazu_od")
        if not data:
            return MSG_NO_DATA.format(data_type="集中市場漲跌證券數統計表")

        return f"集中市場漲跌證券數統計表 (共 {len(data)} 筆):\n\n" + "\n\n".join(format_gain_loss(item) for item in data)

    @mcp.tool
    @handle_api_errors()
    def get_daily_securities_lending_volume(limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢上市上櫃股票當日可借券賣出股數。

        Args:
            limit: 回傳筆數上限（每市場各 limit 筆，預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        data = _client.fetch_data("/SBL/TWT96U")
        if not data:
            return MSG_NO_DATA.format(data_type="上市上櫃股票當日可借券賣出股數")

        # 兩個市場共用同一個 offset：只有「兩邊都翻過尾端」才是真的越界；只有一邊沒資料時，
        # 該區塊整段不印即可。
        page = Page(limit, offset)
        markets = [(title, page.take([item for item in data if item.get(prefix + "Code")]), prefix)
                   for title, prefix in (("上市股票", "TWSE"), ("上櫃股票", "GRETAI"))]
        sections = [format_lending_market(title, paged, prefix) for title, paged, prefix in markets if paged.rows]
        if not sections:
            return page.take(data).out_of_range("上市上櫃股票當日可借券賣出股數資料")
        return f"共有 {len(data)} 筆上市上櫃股票當日可借券賣出股數資料：\n\n" + "\n".join(sections)
