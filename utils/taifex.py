"""Shared helpers for TAIFEX (期交所) tools.

TAIFEX data comes from www.taifex.com.tw's HTML-form CSV download pages (``/cht/3/*Down``).
They accept any date range and, for the latest trading day, carry everything the
openapi.taifex.com.tw endpoints do (verified row by row on 2026-09-29; the download pages
also include rows and values openapi omits). A few tools still read openapi endpoints that
have no download-page counterpart.
"""

import csv
import io
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Literal, TypeVar

from .date_helper import LATEST_LOOKBACK_DAYS, check_order, taipei_today
from .deadline import time_budget
from .errors import InvalidArgument
from .http_transport import BROWSER_USER_AGENT

# TAIFEX requires a browser-like User-Agent (the default stock-mcp/1.0 gets HTML)
TAIFEX_HEADERS = {
    "User-Agent": BROWSER_USER_AGENT,
    "Accept": "application/json",
}

TAIFEX_DOWNLOAD_BASE = "https://www.taifex.com.tw/cht/3"

# Download pages are re-queried when a tool first lists contracts and then fetches one of
# them, when the latest-day lookup re-walks the same empty days, and when several users ask
# about the same day. Five minutes keeps that to one request while still picking up the
# evening publication promptly.
TAIFEX_CACHE_TTL = 300

# Time for the walk back to the latest trading day (utils/deadline.py). A normal lookup takes about
# a second (one to four small requests); without a limit, LATEST_LOOKBACK_DAYS requests to a hanging
# site could take ten minutes.
LATEST_LOOKUP_BUDGET = 60

# Rows a tool writes to one reply (utils.format_capped_rows): a month of TX alone is ~500 rows, 92 days of every
# contract's 三大法人 ~6,000 and one option contract ~23,000 a month.
MAX_OUTPUT_ROWS = 300

ParsedCsv = tuple[list[str], list[list[str]]]
T = TypeVar("T")


def parse_yyyymmdd(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%d")


def parse_date_range(
    start_date: str,
    end_date: str,
    max_span_days: int,
) -> tuple[datetime, datetime]:
    """Check the start/end pair every download tool takes, as one range.

    Each date's format is checked before the tool runs (``toolkit.TradingDate``); what is
    left are the rules across the two, the same for every tool: start not after end, and
    a span within the tool's cap. Raises ``InvalidArgument`` when one is broken.
    """
    check_order(start_date, end_date)
    start_dt, end_dt = parse_yyyymmdd(start_date), parse_yyyymmdd(end_date)
    span_days = (end_dt - start_dt).days
    if span_days > max_span_days:
        raise InvalidArgument(
            f"查詢區間不可超過 {max_span_days} 天（收到 {span_days} 天），"
            f"請縮小 start_date～end_date 範圍後重試"
        )

    return start_dt, end_dt


def decode_and_parse_csv(body: bytes) -> ParsedCsv | None:
    """Decode a Big5 (cp950) CSV response body from a www.taifex.com.tw download endpoint.

    These endpoints return an HTML alert page (not an HTTP error status) when the query is
    rejected (bad/out-of-range dates, missing contract), so that case is detected here and
    signaled as None rather than surfaced as parsed rows. Returns (header, data_rows).
    """
    # cp950 (Microsoft's Big5) rather than Python's strict big5: TAIFEX's CSVs use its
    # extension characters, e.g. 碁 in 宏碁期貨, which big5 turns into mojibake.
    text = body.decode("cp950", errors="replace")
    # Rejected queries and days with nothing published yet come back as an HTML page
    # (starting with <!DOCTYPE HTML ...> or <html>), never as CSV.
    if "DateTime error" in text or text.lstrip().startswith("<"):
        return None

    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        return None

    header, data_rows = rows[0], rows[1:]
    # Tolerate a 1-column length mismatch: some endpoints (e.g. optDataDown) have a
    # trailing comma in the header row that isn't present in data rows.
    min_cols = max(len(header) - 1, 1)
    # Blank lines parse as [] — a day with nothing published yet comes back as a header
    # followed by blank lines.
    data_rows = [r for r in data_rows if len(r) >= min_cols and r[0].strip()]
    if not data_rows:
        return None
    return header, data_rows


def fetch_period(
    fetch: Callable[[datetime, datetime], T | None],
    start_date: str,
    end_date: str,
    max_span_days: int,
    is_complete: Callable[[T], bool] | None = None,
) -> tuple[T | None, str]:
    """Run ``fetch`` for the requested period, or for the latest trading day when both
    dates are empty. ``fetch`` returns what the caller reads (a ``ParsedCsv``, or a gateway's
    typed rows), None when that period has no data.

    Returns (fetched or None, human label of the period); a bad range raises ``InvalidArgument``. With no
    dates it walks back from today (Taiwan time) one day per request until a day has data,
    so a weekend or holiday costs a few small requests rather than one large multi-day
    download. ``is_complete`` lets a caller skip a day that only has part of its data so
    far (e.g. only the overnight 盤後 session while the regular session is still trading).
    """
    if not start_date and not end_date:
        day = taipei_today()
        with time_budget(LATEST_LOOKUP_BUDGET, "可改指定日期，或稍後再試"):
            for _ in range(LATEST_LOOKBACK_DAYS):
                parsed = fetch(day, day)
                if parsed is not None and (is_complete is None or is_complete(parsed)):
                    return parsed, f"{day:%Y%m%d}（最新交易日）"
                day -= timedelta(days=1)
        return None, "最新交易日"

    start_date, end_date = start_date or end_date, end_date or start_date
    start_dt, end_dt = parse_date_range(start_date, end_date, max_span_days)
    label = start_date if start_date == end_date else f"{start_date}～{end_date}"
    return fetch(start_dt, end_dt), label


def download_form(start_dt: date, end_dt: date, **extra: str) -> dict:
    """The form fields every download page takes, plus endpoint-specific ones."""
    return {"queryStartDate": f"{start_dt:%Y/%m/%d}", "queryEndDate": f"{end_dt:%Y/%m/%d}", **extra}


# TAIFEX prints 買權/賣權 on most pages and CALL/PUT on the 三大法人 one; every tool takes either.
CallPut = Literal["", "買權", "賣權", "CALL", "PUT"]  # "" (both sides) or a key of CALL_PUT_SIDES
CALL_PUT_SIDES = {"買權": "買權", "CALL": "買權", "賣權": "賣權", "PUT": "賣權"}


def is_side(published: str, wanted: CallPut) -> bool:
    """Whether a row's 買賣權 (``published``, as printed) is on the side a caller asked for ("" = any)."""
    return not wanted or CALL_PUT_SIDES.get(published.strip().upper()) == CALL_PUT_SIDES[wanted]


def is_contract_code(value: str) -> bool:
    """True for a contract code such as TX / TXF / TXO, False for a Chinese name like 臺股期貨."""
    return value.isascii() and value.replace("_", "").isalnum()


def is_stock_code(value: str) -> bool:
    """True for a stock / ETF code (2330, 0050, 00878), which never starts with a letter."""
    return value[:1].isdigit()
