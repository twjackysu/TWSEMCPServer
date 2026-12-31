"""MI_5MINS_HIST: 發行量加權股價指數歷史資料 — TAIEX daily open, high, low and close for one calendar month.

``GET https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?response=json&date=20250103`` (any day of the month; no
``date`` = this month). Reply::

    {"stat": "OK", "date": "20250103", "title": "114年01月 發行量加權股價指數歷史資料",
     "fields": ["日期", "開盤指數", "最高指數", "最低指數", "收盤指數"],
     "data": [["114/01/02", "22,975.71", "23,038.08", "22,713.63", "22,832.06"], ...]}

Dates before ROC 100 are padded (" 94/01/03"). Same layout checked 2005–2026.
"""

from dataclasses import dataclass
from datetime import date as Date
from decimal import Decimal

from utils.api_client import TWSEAPIClient
from utils.date_helper import parse_roc_date
from utils.errors import UpstreamFormatError
from utils.parse import decimal_or_none

from ..caching import day_month_cache_ttl
from ..columns import column_index, field_names
from ..replies import same_width
from .report import found_report

MI_5MINS_HIST_URL = "https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST"
SOURCE = "MI_5MINS_HIST"
FIELDS = ("日期", "開盤指數", "最高指數", "最低指數", "收盤指數")


@dataclass(frozen=True)
class IndexDay:
    day: Date
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None


@dataclass(frozen=True)
class IndexMonth:
    date: str                    # YYYYMMDD TWSE served
    title: str                   # "114年01月 發行量加權股價指數歷史資料"
    days: list[IndexDay]


def taiex_history(client: TWSEAPIClient, date: str = "") -> IndexMonth | None:
    """TAIEX OHLC for every trading day of the month of ``date`` (YYYYMMDD; "" = this month), or None when TWSE
    answers with anything but OK. Raises ``UpstreamFormatError`` if the reply changed."""
    resp = found_report(client, MI_5MINS_HIST_URL, SOURCE, day_month_cache_ttl(date), date=date)
    if resp is None:
        return None
    served, title = str(resp.get("date") or date), str(resp.get("title") or "")
    data = resp.get("data") or []
    if not data:
        return IndexMonth(date=served, title=title, days=[])
    fields = field_names(resp)
    col = column_index(fields, FIELDS, SOURCE)
    days = []
    for r in same_width(data, fields, SOURCE):
        day = parse_roc_date(r[col["日期"]])
        if day is None:
            raise UpstreamFormatError(f"{SOURCE} 日期格式已變更：{r[col['日期']]!r}")
        days.append(IndexDay(
            day=day,
            open=decimal_or_none(r[col["開盤指數"]]),
            high=decimal_or_none(r[col["最高指數"]]),
            low=decimal_or_none(r[col["最低指數"]]),
            close=decimal_or_none(r[col["收盤指數"]]),
        ))
    return IndexMonth(date=served, title=title, days=days)
