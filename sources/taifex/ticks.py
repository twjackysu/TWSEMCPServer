"""TAIFEX 期貨每筆成交資料: every futures trade of a trading day, for the last 30 trading days.

``GET www.taifex.com.tw/cht/3/dlFutPrevious30DaysSalesData`` links one zip per trading day,
``/file/taifex/Dailydownload/DailydownloadCSV/Daily_YYYY_MM_DD.zip`` (the ``Dailydownload/`` twins are fixed-width
reports). Each zip (~2.5 MB) holds one cp950 CSV of ~600,000–900,000 trades (~45 MB)::

    成交日期,商品代號,到期月份(週別),成交時間,成交價格,成交數量(B+S),近月價格,遠月價格,開盤集合競價
    20261021,BRF    ,202612     ,202827,3521,22,-,-,
    …
    20261022,ZFF    ,202611     ,134414,3751.8,2,-,-,

A trading day's file starts with its night session (from 15:00 the evening before, dated that evening, past midnight),
then the day session (08:45–13:45); before the day session opens the newest file holds only the night session. Codes
and months are space-padded; months are "202611" or weekly "202610W4", and a calendar spread's is "202610/202611"
(its price is the spread, possibly negative). 成交數量(B+S) counts both sides of each trade.
"""

import io
import re
import zipfile
import zlib
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from sys import intern
from typing import NamedTuple

from utils.api_client import TWSEAPIClient, is_zip
from utils.date_helper import taipei_today
from utils.errors import UpstreamFormatError
from utils.taifex import TAIFEX_DOWNLOAD_BASE, TAIFEX_HEADERS

from ..columns import column_index

PAGE_URL = f"{TAIFEX_DOWNLOAD_BASE}/dlFutPrevious30DaysSalesData"
ZIP_BASE = "https://www.taifex.com.tw/file/taifex/Dailydownload/DailydownloadCSV"
_ZIP_RE = re.compile(r"DailydownloadCSV/Daily_(\d{4})_(\d{2})_(\d{2})\.zip")
# The page lists a new day once per evening, and that day's file grows until its day session has closed.
LATEST_CACHE_TTL = 600
# A past trading day's file never changes.
PAST_DAY_CACHE_TTL = 6 * 3600
SOURCE = "期交所每筆成交 CSV"
FIELDS = ("成交日期", "商品代號", "到期月份(週別)", "成交時間", "成交價格", "成交數量(B+S)")


class Trade(NamedTuple):
    """One trade. A NamedTuple rather than a dataclass: a contract has ~80,000 of them a day."""
    date: str     # 成交日期 YYYYMMDD (a night trade after midnight carries the next date)
    month: str    # 到期月份(週別) without its padding ("202611", "202610W4")
    time: int     # 成交時間 HHMMSS as a number (84500 = 08:45:00)
    price: float  # 成交價格
    volume: int   # 成交數量(B+S): both sides, so contracts = volume / 2


def ticks_cache_ttl(day: str) -> int:
    """How long ``day``'s trades may be reused."""
    return PAST_DAY_CACHE_TTL if day < f"{taipei_today():%Y%m%d}" else LATEST_CACHE_TTL


def trading_days(client: TWSEAPIClient) -> list[str]:
    """The YYYYMMDD days the download page offers, newest first. Raises ``UpstreamFormatError`` when it links
    none (a redesigned page)."""
    page = client.fetch_bytes(PAGE_URL, headers=TAIFEX_HEADERS, timeout=60, cache_ttl=LATEST_CACHE_TTL,
                              cache_if=lambda body: b"DailydownloadCSV" in body)
    days = sorted({"".join(m) for m in _ZIP_RE.findall(page.decode("utf-8", errors="replace"))}, reverse=True)
    if not days:
        raise UpstreamFormatError("期交所每筆成交下載頁找不到任何檔案連結，頁面可能改版")
    return days


@contextmanager
def _csv(client: TWSEAPIClient, day: str) -> Iterator[tuple[dict[str, int], Iterator[str]]]:
    """(column positions, data lines) of ``day``'s CSV (the zip's only file), decompressed as it is read: the
    whole file as one list of lines takes ten times the memory of the trades picked from it."""
    url = f"{ZIP_BASE}/Daily_{day[:4]}_{day[4:6]}_{day[6:]}.zip"
    body = client.fetch_bytes(url, headers=TAIFEX_HEADERS, timeout=120, cache_ttl=ticks_cache_ttl(day), cache_if=is_zip)
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as zf, zf.open(zf.namelist()[0]) as raw:
            lines = io.TextIOWrapper(raw, encoding="cp950", errors="replace")
            header = next(lines, "")
            if not header.strip():
                raise UpstreamFormatError(f"{SOURCE} {day} 是空檔案")
            yield column_index(header.split(","), FIELDS, SOURCE), lines
    except (zipfile.BadZipFile, zlib.error, IndexError):
        raise UpstreamFormatError(f"期交所每筆成交 {day} 的下載內容不是 zip 或是空的") from None


def trades(client: TWSEAPIClient, day: str, contracts: Collection[str]) -> dict[str, list[Trade]]:
    """Each of ``contracts``' single-month trades on trading day ``day`` (one of ``trading_days``), in file order
    (night session, then day session); calendar spreads are left out. One pass over the file (~45 MB), so ask for
    every contract needed at once. Raises ``UpstreamFormatError`` if the header changed or one of the rows does not
    read as numbers."""
    out: dict[str, list[Trade]] = {contract: [] for contract in contracts}
    with _csv(client, day) as (col, lines):
        date, code, month, hhmmss, price, volume = (col[f] for f in FIELDS)
        width = max(col.values()) + 1
        wanted: dict[str, list[Trade] | None] = {}  # the code as printed, space-padded → its list, None to skip
        for line in lines:
            head = line.split(",", code + 1)  # only up to the code: most lines are other contracts'
            if len(head) <= code:
                continue
            padded = head[code]
            if padded not in wanted:
                wanted[padded] = out.get(padded.strip())
            found = wanted[padded]
            if found is None:
                continue
            cells = line.split(",")
            if len(cells) < width:
                raise UpstreamFormatError(f"{SOURCE} {day} 資料列欄數不足：{line[:120]}")
            if "/" in cells[month]:
                continue
            try:
                # A day has a handful of dates and months: one shared string each, not one per trade.
                found.append(Trade(intern(cells[date].strip()), intern(cells[month].strip()), int(cells[hhmmss]),
                                 float(cells[price]), int(cells[volume])))
            except ValueError:
                raise UpstreamFormatError(f"{SOURCE} {day} 成交時間／價格／數量格式已變更：{line[:120]}") from None
    return out


def products(client: TWSEAPIClient, day: str) -> list[str]:
    """Every product code traded on ``day``, sorted."""
    with _csv(client, day) as (col, lines):
        code = col["商品代號"]
        padded = {cells[code] for cells in (line.split(",", code + 1) for line in lines) if len(cells) > code}
    return sorted({c.strip() for c in padded})
