"""MI_5MINS: 每 5 秒委託成交統計 — the listed market's running totals of orders and trades through one trading day.

``GET https://www.twse.com.tw/rwd/zh/afterTrading/MI_5MINS?response=json&date=20250103`` (no ``date`` = latest day).
Reply::

    {"stat": "OK", "date": "20250103", "title": "114年01月03日每5秒委託成交統計",
     "fields": ["時間", "累積委託買進筆數", "累積委託買進數量", "累積委託賣出筆數", "累積委託賣出數量", "累積成交筆數",
                "累積成交數量", "累積成交金額"],
     "data": [["09:00:00", "372,831", "4,892,915", "331,294", "1,476,263", "0", "0", "0"], ...,
              ["13:30:00", "13,492,558", "20,455,875", "15,723,365", "11,585,903", "1,665,146", "6,157,389", "330,392"]]}

A row every 5 seconds since 2014-12-29 (3,241 a day); before that every 10, before 2014-02-24 every 15, and before
2011-01-17 every minute, printed "09:00" (the reply's own notes). The whole market (stocks, funds, warrants) without odd lots, block trades and the fixed-price session; quantities are in trading
units (1,000 shares for nearly everything), amounts in NT$ million. Same fields checked 2004–2026. The OpenAPI list of the
same name is this report a day later: on 2026-12-31 at 23:20 it still held 12-30 (same last row), without saying so.
"""

from dataclasses import dataclass

from utils.api_client import TWSEAPIClient
from utils.parse import int_or_none

from ..caching import day_cache_ttl
from ..columns import column_index, field_names
from ..replies import same_width
from .report import found_report

MI_5MINS_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_5MINS"
SOURCE = "MI_5MINS"
FIELDS = ("時間", "累積委託買進筆數", "累積委託買進數量", "累積委託賣出筆數", "累積委託賣出數量", "累積成交筆數", "累積成交數量", "累積成交金額")


@dataclass(frozen=True)
class RunningTotals:
    """The day's totals up to ``time``."""
    time: str                    # "13:30:00"; "13:30" before 2011-01-17
    bid_orders: int | None       # 累積委託買進筆數
    bid_volume: int | None       # 累積委託買進數量 (trading units)
    ask_orders: int | None
    ask_volume: int | None
    transactions: int | None     # 累積成交筆數
    volume: int | None           # 累積成交數量 (trading units)
    value_millions: int | None   # 累積成交金額 (NT$ million)


@dataclass(frozen=True)
class OrderStatistics:
    date: str                    # YYYYMMDD TWSE served
    rows: list[RunningTotals]    # through the day, the opening first


def order_statistics(client: TWSEAPIClient, date: str = "") -> OrderStatistics | None:
    """The running totals of ``date`` (YYYYMMDD; "" = latest day), or None when TWSE has none (not a trading day).
    Raises ``UpstreamFormatError`` if the reply changed."""
    resp = found_report(client, MI_5MINS_URL, SOURCE, day_cache_ttl(date), date=date)
    if resp is None or not resp.get("data"):
        return None
    fields = field_names(resp)
    col = column_index(fields, FIELDS, SOURCE)
    time, *totals = (col[name] for name in FIELDS)
    return OrderStatistics(date=str(resp.get("date") or date), rows=[
        RunningTotals(str(r[time]).strip(), *(int_or_none(r[i]) for i in totals)) for r in same_width(resp["data"], fields, SOURCE)])
