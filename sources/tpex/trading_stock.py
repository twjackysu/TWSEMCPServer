"""TPEx afterTrading/tradingStock: one OTC security's daily trading for one calendar month.

``GET https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock?code=6488&date=2026/10/01&response=json``
(any day of the month). Reply::

    {"stat": "ok", "date": "20261001", "code": "6488", "name": "環球晶",
     "tables": [{"title": "個股日成交資訊", "subtitle": "6488 環球晶 115年10月",
                 "fields": ["日 期", "成交張數", "成交仟元", "開盤", "最高", "最低", "收盤", "漲跌", "筆數"],
                 "data": [["115/10/01", "24,330", "26,580,157", "1,055.00", "1,135.00", "1,045.00",
                           "1,085.00", "50.00", "39,220"], ...]}]}

A code TPEx does not trade (a listed stock, a typo) or a month without trades answers ``stat``
"ok" with an empty table. Unlike TWSE's STOCK_DAY (sources/twse/stock_day.py), volume is in
thousands of shares and value in NT$ thousands, and 漲跌 has no "+" sign. The volume column is
成交張數 from 2025-01 and 成交仟股 in every earlier month (checked back to 2005): the same number,
1 張 being 1,000 shares.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from utils.api_client import TWSEAPIClient
from utils.date_helper import parse_roc_date, slash_date
from utils.errors import UpstreamFormatError
from utils.parse import decimal_or_none, int_or_none

from ..caching import month_cache_ttl
from ..columns import column_index
from ..replies import first_table, same_width

TRADING_STOCK_URL = "https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock"
SOURCE = "afterTrading/tradingStock"
# Published as "日 期"; names are compared without spaces so that one does not matter.
FIELDS = ("日期", "成交仟元", "開盤", "最高", "最低", "收盤", "漲跌", "筆數")
VOLUME_FIELDS = ("成交張數", "成交仟股")  # from 2025-01 / before


@dataclass(frozen=True)
class TradingStockRow:
    day: date
    lots: int | None             # 成交張數 / 成交仟股 (1 張 = 1,000 shares)
    value_thousands: int | None  # 成交仟元 (NT$ thousand)
    open: Decimal | None         # Decimal keeps the printed digits ("1085.00"); None on "--"
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    change: str                     # 漲跌 exactly as published: "50.00", "-0.50", "0.00"
    transactions: int | None     # 筆數


@dataclass(frozen=True)
class TradingStockMonth:
    code: str
    name: str
    rows: list[TradingStockRow]     # empty for a month without trades


def trading_stock_month(client: TWSEAPIClient, code: str, year: int, month: int) -> TradingStockMonth | None:
    """``code``'s trading days in ``year``-``month``, or None when it is not an OTC code: TPEx answers every code with
    an empty table, and only one it knows with its ``name`` (checked 2026-12-31 with stocks, ETFs and a future
    month). Raises ``UpstreamFormatError`` if the reply's shape or columns changed."""
    resp = client.fetch_json(
        TRADING_STOCK_URL,
        params={"code": code, "date": slash_date(f"{year}{month:02d}01"), "response": "json"},
        cache_ttl=month_cache_ttl(year, month),
    )
    table = first_table(resp, SOURCE)
    data, name = table.get("data") or [], str(resp.get("name") or "").strip()
    if not data:
        return TradingStockMonth(code=code, name=name, rows=[]) if name else None
    fields = ["".join(str(f).split()) for f in table.get("fields") or []]
    volume = next((name for name in VOLUME_FIELDS if name in fields), VOLUME_FIELDS[0])
    col = column_index(fields, FIELDS + (volume,), SOURCE)
    rows = []
    for r in same_width(data, fields, SOURCE):
        day = parse_roc_date(r[col["日期"]])
        if day is None:
            raise UpstreamFormatError(f"{SOURCE} 日期格式已變更：{r[col['日期']]!r}")
        rows.append(TradingStockRow(
            day=day,
            lots=int_or_none(r[col[volume]]),
            value_thousands=int_or_none(r[col["成交仟元"]]),
            open=decimal_or_none(r[col["開盤"]]),
            high=decimal_or_none(r[col["最高"]]),
            low=decimal_or_none(r[col["最低"]]),
            close=decimal_or_none(r[col["收盤"]]),
            change=str(r[col["漲跌"]]),
            transactions=int_or_none(r[col["筆數"]]),
        ))
    return TradingStockMonth(code=code, name=name, rows=rows)
