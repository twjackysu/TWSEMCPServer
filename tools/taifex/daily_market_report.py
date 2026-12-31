"""TAIFEX futures / options daily market report (每日行情), latest day or any past period.

Source: www.taifex.com.tw download pages futDataDown / optDataDown, read through
sources/taifex/daily_report.py. These replace the openapi DailyMarketReportFut /
DailyMarketReportOpt tools and the former *_daily_history tools. On 2026-09-29 the download pages
carried every openapi row with the same values, plus calendar-spread rows for futures and real
best-bid/ask and historical high/low for ~2,000 option rows that openapi left as "-".
``commodity_id="all"`` returns every contract, which is how available contract codes are listed.
"""

from typing import Callable, Iterable, List, Optional, Tuple, TypeVar
from fastmcp import FastMCP
from utils import TWSEAPIClient, cap_rows, plain
from toolkit import Limit, TradingDate, handle_api_errors
from utils.taifex import CallPut, fetch_period, is_side, is_stock_code
from sources.taifex.openapi import stock_futures
from sources.taifex.daily_report import (
    ALL_CONTRACTS,
    FuturesQuote,
    OptionQuote,
    futures_quotes,
    has_regular_session,
    option_quotes,
)

# Server-enforced ~1 month per request.
MAX_SPAN_DAYS = 31
# Ceiling on rows written to a response: a month of TX alone is ~500 rows, and a single
# option contract month is ~23,000 rows over a month.
MAX_OUTPUT_ROWS = 300


Quote = TypeVar("Quote", FuturesQuote, OptionQuote)


def fetch_quotes(client: TWSEAPIClient, gateway: Callable[..., Optional[List[Quote]]], contract: str,
                 start_date: str, end_date: str) -> Tuple[Optional[List[Quote]], str]:
    """``contract``'s quotes of the period, or of the latest day whose regular session is in, and the period's label."""
    return fetch_period(lambda start_dt, end_dt: gateway(client, contract, start_dt, end_dt), start_date, end_date,
                        MAX_SPAN_DAYS, is_complete=has_regular_session)


def list_contracts(client: TWSEAPIClient, gateway: Callable[..., Optional[List[Quote]]], kind: str,
                   start_date: str, end_date: str) -> str:
    quotes, label = fetch_quotes(client, gateway, ALL_CONTRACTS, start_date, end_date)
    if quotes is None:
        return f"查無 {label} 的{kind}行情資料"
    contracts = sorted({q.contract for q in quotes})
    return f"{label} 可用{kind}契約代碼（共 {len(contracts)} 種）：\n" + "、".join(contracts)


def format_futures(q: FuturesQuote, name_contract: bool) -> str:
    month = f"{q.contract} {q.month}" if name_contract else q.month
    return (
        f"{q.day:%Y/%m/%d} | {month} | {q.session} | 開:{plain(q.open)} 高:{plain(q.high)} 低:{plain(q.low)} "
        f"收:{plain(q.close)} | 漲跌:{plain(q.change)}({q.change_pct}) | 量:{plain(q.volume)} | "
        f"結算:{plain(q.settlement)} | 未平倉:{plain(q.open_interest)} | 最佳買/賣:{plain(q.best_bid)}/{plain(q.best_ask)}"
    )


def format_option(q: OptionQuote) -> str:
    return (
        f"{q.day:%Y/%m/%d} | {q.month} {q.call_put} 履約:{plain(q.strike)} | {q.session} | 開:{plain(q.open)} "
        f"高:{plain(q.high)} 低:{plain(q.low)} 收:{plain(q.close)} | 量:{plain(q.volume)} | "
        f"結算:{plain(q.settlement)} | 未平倉:{plain(q.open_interest)} | 最佳買/賣:{plain(q.best_bid)}/{plain(q.best_ask)}"
    )


def most_traded(quotes: Iterable[OptionQuote], per_day: int) -> List[OptionQuote]:
    """The ``per_day`` quotes with the most volume of each day, days in order."""
    shown: List[OptionQuote] = []
    left = {}
    for q in sorted(quotes, key=lambda q: (q.day, -(q.volume or 0))):
        left[q.day] = left.get(q.day, per_day) - 1
        if left[q.day] >= 0:
            shown.append(q)
    return shown


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_daily_futures_market_report(contract: str = "TX", start_date: TradingDate = "", end_date: TradingDate = "") -> str:
        """查詢期貨每日交易行情（開高低收、漲跌、成交量、結算價、未平倉量、最後最佳買賣價）：
        預設最新交易日，也可指定任意過去區間（最長一個月，資料可回溯至 2020 年以前）。
        常用契約代碼：TX（臺股期貨，俗稱台指期）、MTX（小型臺指）、TE（電子期貨）、TF（金融期貨）。
        也可直接填股票／ETF 代號（例如 "2330"、"0050"），會列出該標的所有股票期貨契約
        （標準型與小型，例如台積電 CDF、QFF）。

        回傳：每個交易日、每個到期月份、一般與盤後時段的行情；價差組合只列出有成交的

        Args:
            contract: 期貨契約代碼，預設 TX；或股票／ETF 代號。留空則列出所有可用契約代碼
            start_date: 起始日期 西元 YYYYMMDD（選填，留空＝最新交易日）
            end_date: 結束日期 西元 YYYYMMDD（選填，預設同 start_date）。區間不可超過一個月
        """
        contract = contract.strip().upper()
        if not contract:
            return list_contracts(_client, futures_quotes, "期貨", start_date, end_date)

        title, contracts = contract, [contract]
        if is_stock_code(contract):
            matches = stock_futures(_client, contract)
            if not matches:
                return f"{contract} 沒有股票期貨（股票期貨標的清單中查無此代號）"
            contracts = [m.contract for m in matches]
            title = f"{contract} {matches[0].stock_name} 股票期貨（{'、'.join(contracts)}）"

        quotes, label = [], ""
        for code in contracts:
            found, label = fetch_quotes(_client, futures_quotes, code, start_date, end_date)
            # 價差組合（到期月份含 "/"）多半整天無成交，只保留有成交的
            quotes += [q for q in found or [] if "/" not in q.month or q.volume]
        if not quotes:
            return f"查無契約 {contract} 在 {label} 的行情資料，請確認契約代碼（留空 contract 可列出可用代碼）"

        shown, cap_note = cap_rows(quotes, MAX_OUTPUT_ROWS, "請縮小 start_date～end_date")
        lines = [f"【期貨每日交易行情】{title} | {label}（共 {len(quotes)} 筆{cap_note}）\n"]
        return "\n".join(lines + [format_futures(q, name_contract=len(contracts) > 1) for q in shown])

    @mcp.tool
    @handle_api_errors()
    def get_daily_options_market_report(contract: str = "TXO", start_date: TradingDate = "", end_date: TradingDate = "",
                                        contract_month: str = "", call_put: CallPut = "", limit: Limit = 30) -> str:
        """查詢選擇權每日交易行情：預設最新交易日，也可指定任意過去區間（最長一個月）。
        未指定 contract_month 時，每個交易日只列有成交的履約價，依成交量由大到小取前 limit 筆，並附上可用到期月份；
        指定 contract_month 時列出該到期月份的完整履約價序列。
        常用契約代碼：TXO（臺指選擇權）、TEO（電子選擇權）、TFO（金融選擇權）。

        回傳：履約價、買賣權、開高低收、成交量、結算價、未平倉量、最後最佳買賣價

        Args:
            contract: 選擇權契約代碼，預設 TXO。留空則列出所有可用契約代碼
            start_date: 起始日期 西元 YYYYMMDD（選填，留空＝最新交易日）
            end_date: 結束日期 西元 YYYYMMDD（選填，預設同 start_date）。區間不可超過一個月
            contract_month: 到期月份/週次，例如「202610」或「202610W1」（選填）
            call_put: 篩選「買權」（CALL）或「賣權」（PUT），留空則顯示全部
            limit: 未指定 contract_month 時，每個交易日顯示的筆數（依成交量排序，預設 30）
        """
        contract = contract.strip().upper()
        if not contract:
            return list_contracts(_client, option_quotes, "選擇權", start_date, end_date)

        quotes, label = fetch_quotes(_client, option_quotes, contract, start_date, end_date)
        if quotes is None:
            return f"查無契約 {contract} 在 {label} 的選擇權行情資料，請確認契約代碼（留空 contract 可列出可用代碼）"
        months = "、".join(sorted({q.month for q in quotes}))
        quotes = [q for q in quotes if is_side(q.call_put, call_put)]

        if contract_month:
            quotes = [q for q in quotes if q.month == contract_month]
            if not quotes:
                return f"查無 {contract} 到期月份 {contract_month} 在 {label} 的資料。可用到期月份：{months}"
            shown, cap_note = cap_rows(quotes, MAX_OUTPUT_ROWS, "請縮小 start_date～end_date，或加上 call_put")
            header = f"【選擇權每日交易行情】{contract} {contract_month} | {label}（共 {len(quotes)} 筆{cap_note}）\n"
        else:
            traded = [q for q in quotes if q.volume]
            shown = most_traded(traded, limit)
            header = (
                f"【選擇權每日交易行情】{contract} | {label}（有成交共 {len(traded)} 筆，每日依成交量取前 {limit} 筆）\n"
                f"可用到期月份：{months}（指定 contract_month 可查完整履約價序列）\n"
            )
        return "\n".join([header, *(format_option(q) for q in shown)])
