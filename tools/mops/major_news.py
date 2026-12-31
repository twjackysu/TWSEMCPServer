"""Material information (重大訊息) from MOPS: a company's announcements over a year, or the
whole market's announcements on one day, with the full text for a company's announcements.

Replaces the OpenAPI /opendata/t187ap04_L tool. On 2026-09-29 all 115 of its announcements
(listed companies, latest day only) were among MOPS t05st02's 205 for that day, which also
covers OTC, emerging and public companies and any past date. t187ap04_L carried each
announcement's full text inline; MOPS lists subjects and serves the text per announcement
(t05st01_detail / t05st02_detail), so this tool fetches it for a named company's page. All three are
read through ``sources.mops.major_news``.
"""

from datetime import timedelta
from typing import Literal, Optional
from fastmcp import FastMCP
from sources.mops.major_news import NewsLink, company_news, market_news, news_detail
from utils import TWSEAPIClient, format_titled_list, truncate
from toolkit import Limit, Offset, StockCode, TradingDate, Year, handle_api_errors
from utils.deadline import time_budget
from utils.mops import to_roc_year
from utils.date_helper import LATEST_LOOKBACK_DAYS, roc_date, roc_year_of, taipei_today

Market = Literal["", "sii", "otc", "rotc", "pub"]  # "" (every market) or a key of MARKET_LABELS
MARKET_LABELS = {"sii": "上市", "otc": "上櫃", "rotc": "興櫃", "pub": "公發"}
# Each full text costs one MOPS request, so a company page shows at most this many.
MAX_DETAILED = 10
MAX_TEXT_CHARS = 1500
# Time for one call's requests: a company's list and up to MAX_DETAILED full texts, or the walk back to the latest
# day with announcements.
NEWS_BUDGET = 60


def _one_line(text) -> str:
    """Subjects often contain line breaks; keep each announcement on one line."""
    return " ".join(str(text).split())


def format_detail(client: TWSEAPIClient, link: Optional[NewsLink]) -> str:
    """Full text of one announcement from its 詳細資料 link, "" when it has none."""
    d = news_detail(client, link) if link else None
    if d is None:
        return ""
    return (
        f"\n  符合條款:{d.clause} | 事實發生日:{d.fact_date} | 發言人:{d.spokesperson}（{d.spokesperson_title}）\n"
        f"  說明:{truncate(d.text, MAX_TEXT_CHARS)}"
    )


def company_reply(client: TWSEAPIClient, code: str, date: str, year: str, limit: int, offset: int) -> str:
    """One company's announcements of a year (or of ``date`` alone), newest first, with their full text."""
    roc_day = roc_date(date) if date else ""  # as MOPS prints 發言日期: 115/09/10
    roc_year = to_roc_year(year) if year else (roc_year_of(date) if date else taipei_today().year - 1911)
    news = company_news(client, code, roc_year)
    rows = [a for a in (news.announcements if news else []) if not roc_day or a.date == roc_day]
    if news is None or not rows:
        return f"查無 {code} 在 {roc_day or f'民國{roc_year}年'} 的重大訊息"

    rows.sort(key=lambda a: (a.date, a.time), reverse=True)
    title = f"{news.name or rows[0].name}({code}) 重大訊息 民國{roc_year}年" + (f"（{roc_day}）" if roc_day else "")
    return format_titled_list(
        rows, title, lambda a: f"{a.date} {a.time} | {_one_line(a.subject)}{format_detail(client, a.link)}",
        min(limit, MAX_DETAILED), offset,  # each full text costs a MOPS request
        data_type=f"{code} 的重大訊息", note=f"由新到舊，每頁最多 {MAX_DETAILED} 則含全文", unit="則")


def market_reply(client: TWSEAPIClient, date: str, market: str, limit: int, offset: int) -> str:
    """Every company's announcements on ``date``, or on the latest day that has any."""
    today = taipei_today()
    days = [date] if date else [f"{today - timedelta(days=i):%Y%m%d}" for i in range(LATEST_LOOKBACK_DAYS)]
    served, rows = next(((day, news) for day in days if (news := market_news(client, day))), ("", []))
    if not rows:
        return f"查無 {date or '最近'} 的重大訊息"
    if market:
        rows = [a for a in rows if a.market == market]
        if not rows:
            return f"查無 {served} {MARKET_LABELS[market]}公司的重大訊息"
    return format_titled_list(
        rows, f"查詢日 {served} 全市場重大訊息",
        lambda a: f"{a.date} {a.time} | {MARKET_LABELS.get(a.market, a.market)} {a.code} {a.name} | {_one_line(a.subject)}",
        limit, offset, data_type=f"{served} 的重大訊息", note="指定 code 可看各則全文", unit="則")


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    @time_budget(NEWS_BUDGET, "請縮小 limit，或稍後再試")
    def get_company_major_news(code: StockCode = "", date: TradingDate = "", year: Year = "", market: Market = "",
                               limit: Limit = 50, offset: Offset = 0) -> str:
        """查詢重大訊息（公開資訊觀測站），上市、上櫃、興櫃、公發公司皆可。
        指定 code：列出該公司某年度的重大訊息（由新到舊，每則附符合條款、事實發生日與說明全文）。
        不指定 code：列出某一天全市場的重大訊息主旨（預設最近一個有公告的日子）。

        回傳：發言日期與時間、公司、主旨；指定 code 時另含符合條款、事實發生日、發言人與說明全文

        Args:
            code: 股票代號（選填），例如 "2330"
            date: 發言日期 西元 YYYYMMDD（選填）。搭配 code 時只看該日；不搭配 code 時查該日全市場
            year: 年度，西元或民國（選填，僅搭配 code；預設今年）
            market: 市場別篩選（選填，僅全市場模式）：sii 上市、otc 上櫃、rotc 興櫃、pub 公發
            limit: 回傳則數上限（預設 50；指定 code 時每頁最多 10 則，因每則全文需另外查詢）
            offset: 跳過前 N 則（預設 0，搭配 limit 分頁）
        """
        if code:
            return company_reply(_client, code, date, year, limit, offset)
        return market_reply(_client, date, market, limit, offset)
