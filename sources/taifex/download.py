"""What every TAIFEX download-page gateway shares: post the page's form for a date range, decode the
cp950 CSV, find the columns by their header names.

A download page (``www.taifex.com.tw/cht/3/<page>``) answers a POST of ``queryStartDate`` /
``queryEndDate`` (YYYY/MM/DD) plus page-specific fields with a CSV whose first line names the
columns. A day or range without data, or a rejected query, is just that header or an HTML page with
TAIFEX's own notice (``utils.taifex.decode_and_parse_csv`` turns both into None, and raises on any
other page). Some pages end the header with a trailing comma their rows lack, so a row may be one cell
shorter than the header.

A gateway built on this module looks its columns up by name (``download_table``), turns each row
into a frozen dataclass, and parses numbers with ``number`` / ``count``: TAIFEX prints no thousands
separators and "-" where there is no value. A month of TXO is 131,314 rows whose million numbers are
mostly the same few (strikes, "0", "-"), so a printed value is parsed once and shared.
"""

from collections.abc import Iterator, Sequence
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache

from utils.api_client import TWSEAPIClient
from utils.errors import UpstreamFormatError
from utils.parse import decimal_or_none, int_or_none
from utils.taifex import TAIFEX_CACHE_TTL, TAIFEX_HEADERS, decode_and_parse_csv, download_form, is_download_reply

from ..columns import column_index

# Distinct printed values kept parsed; a month of TXO has about 3,200.
PARSED_VALUES = 8192


def download_table(client: TWSEAPIClient, url: str, source: str, required: Sequence[str],
                   start: date, end: date, **form: str) -> tuple[dict[str, int], Iterator[list[str]]] | None:
    """(column positions by name, data rows) of ``url`` for ``start``..``end``, or None when TAIFEX has
    no data for it. The rows are read once, as they are asked for. Raises ``UpstreamFormatError`` if a
    ``required`` column is gone, a row is too short to hold them, or TAIFEX answered with some other page."""
    body = client.fetch_bytes(url, method="POST", headers=TAIFEX_HEADERS, data=download_form(start, end, **form),
                              cache_ttl=TAIFEX_CACHE_TTL, cache_if=is_download_reply)
    parsed = decode_and_parse_csv(body)
    if parsed is None:
        return None
    header, rows = parsed
    col = column_index([h.strip() for h in header], required, source)
    return col, _wide_enough(rows, max(col.values()) + 1, source)


def _wide_enough(rows: Iterator[list[str]], width: int, source: str) -> Iterator[list[str]]:
    for r in rows:
        if len(r) < width:
            raise UpstreamFormatError(f"{source} 資料列只有 {len(r)} 欄，讀不到第 {width} 欄：{r}")
        yield r


@lru_cache(maxsize=1024)
def trade_date(value: str, source: str) -> date:
    """A row's 交易日期 / 日期, published as YYYY/MM/DD."""
    try:
        return datetime.strptime(value.strip(), "%Y/%m/%d").date()
    except ValueError:
        raise UpstreamFormatError(f"{source} 日期格式已變更：{value!r}") from None


@lru_cache(maxsize=PARSED_VALUES)
def number(value: str) -> Decimal | None:
    """A price as published ("22935", "9.9", "5200.0000"); None for "-"."""
    return decimal_or_none(value)


@lru_cache(maxsize=PARSED_VALUES)
def count(value: str) -> int | None:
    """A volume / open interest ("62488"); None for "-"."""
    return int_or_none(value)
