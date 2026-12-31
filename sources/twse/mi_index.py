"""MI_INDEX: TWSE's after-close report for one trading day — per-stock quotes, the index board and how many securities
rose and fell.

``GET https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?response=json&type=<type>[&date=YYYYMMDD]``
(no ``date`` = latest trading day). The reply has ``stat``, ``date`` (the day it covers) and a
``tables`` list; each table has ``title``, ``fields`` and ``data``. Which tables come back depends on
``type``:

- ``ALLBUT0999`` (all except warrants/CBBCs) or a two-digit industry code (``24`` = 半導體業): a
  quote table titled "115年09月30日 每日收盤行情(全部(不含權證、牛熊證、可展延牛熊證))" /
  "…每日收盤行情(半導體業)" with columns 證券代號, 證券名稱, 成交股數, 成交筆數, 成交金額, 開盤價,
  最高價, 最低價, 收盤價, 漲跌(+/-), 漲跌價差, 最後揭示買/賣價/量, 本益比. 漲跌(+/-) is HTML
  (``<p style= color:red>+</p>``, ``-``, blank, ``X`` = 除權息) and 漲跌價差 is unsigned. Prices are "--"
  without trades; 本益比 can be "" in industry tables.
- ``IND``: index tables (價格指數／報酬指數 × 臺灣證券交易所／跨市場／臺灣指數公司) with columns
  指數 (報酬指數 in the return tables), 收盤指數, 漲跌(+/-) (HTML), 漲跌點數 (unsigned),
  漲跌百分比(%) (signed), 特殊處理註記.
- ``MS``: 大盤統計資訊 and, from August 2011 on, "漲跌證券數合計" with columns 類型, 整體市場, 股票 and the rows
  上漲(漲停) "5,948(54)", 下跌(跌停) "4,843(232)", 持平 "1,046", 未成交, 無比價.

A non-trading day answers with another ``stat`` and no tables.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from utils.api_client import TWSEAPIClient
from utils.errors import UpstreamFormatError
from utils.parse import decimal_or_none, int_or_none

from ..caching import day_cache_ttl
from ..columns import column_index, field_names
from ..markup import strip_tags
from ..replies import same_width
from .report import found_report

MI_INDEX_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
QUOTE_TABLE_MARK = "每日收盤行情"
QUOTE_FIELDS = ("證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價",
                "漲跌(+/-)", "漲跌價差", "本益比")
INDEX_FIELDS = ("收盤指數", "漲跌(+/-)", "漲跌點數", "漲跌百分比(%)")

BREADTH_TABLE = "漲跌證券數合計"
BREADTH_SCOPES = ("整體市場", "股票")
BREADTH_SINCE = "20110810"  # the first day seen with the table (2011-07-11 has none)

_COUNT_RE = re.compile(r"([\d,]+)(?:\(([\d,]+)\))?")
_GROUP_RE = re.compile(re.escape(QUOTE_TABLE_MARK) + r"\((.*)\)\s*$")


def _signed(direction: str, points: Decimal | None) -> Decimal | None:
    return -points if points is not None and direction == "-" else points


@dataclass(frozen=True)
class StockQuote:
    code: str
    name: str
    volume: int | None          # 成交股數
    transactions: int | None    # 成交筆數
    value: int | None           # 成交金額 (NT$)
    open: Decimal | None        # Decimal keeps the printed digits; None on "--"
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    direction: str                 # 漲跌(+/-) without its HTML: "+", "-", "" (unchanged) or "X" (除權息)
    change_points: Decimal | None  # 漲跌價差, unsigned as published
    pe: Decimal | None          # 本益比; None when blank

    @property
    def change(self) -> Decimal | None:
        """漲跌價差 with its sign (negative when the direction is "-")."""
        return _signed(self.direction, self.change_points)


@dataclass(frozen=True)
class QuoteTable:
    date: str                      # YYYYMMDD of the day the reply covers
    title: str
    group: str                     # what the title's 每日收盤行情(…) names: "半導體業", "全部(…)"
    quotes: list[StockQuote]


@dataclass(frozen=True)
class IndexQuote:
    name: str
    close: Decimal | None
    direction: str                 # "+" / "-" / ""
    change_points: Decimal | None  # unsigned as published
    change_pct: Decimal | None  # signed as published
    note: str                      # 特殊處理註記

    @property
    def change(self) -> Decimal | None:
        return _signed(self.direction, self.change_points)


@dataclass(frozen=True)
class IndexTable:
    title: str                     # "115年09月30日 價格指數(臺灣證券交易所)", "報酬指數(跨市場)", …
    quotes: list[IndexQuote]


@dataclass(frozen=True)
class IndexBoard:
    date: str                      # YYYYMMDD of the day the reply covers
    tables: list[IndexTable]


@dataclass(frozen=True)
class Breadth:
    scope: str         # 整體市場 (with funds, warrants …) or 股票
    up: int            # 上漲, 漲停 included
    limit_up: int      # 漲停
    down: int
    limit_down: int
    unchanged: int     # 持平
    untraded: int      # 未成交
    incomparable: int  # 無比價


@dataclass(frozen=True)
class BreadthDay:
    date: str              # YYYYMMDD of the day the reply covers
    scopes: list[Breadth]


def _fetch(client: TWSEAPIClient, select: str, date: str) -> dict | None:
    return found_report(client, MI_INDEX_URL, "MI_INDEX", day_cache_ttl(date), type=select, date=date)


def stock_quotes(client: TWSEAPIClient, select: str = "ALLBUT0999", date: str = "") -> QuoteTable | None:
    """The 每日收盤行情 table for ``select`` (ALLBUT0999 or an industry code) on ``date``
    (YYYYMMDD, "" = latest). None when TWSE has none (not a trading day, no such group)."""
    resp = _fetch(client, select, date)
    if resp is None:
        return None
    table = next((t for t in resp.get("tables") or [] if QUOTE_TABLE_MARK in (t.get("title") or "")), None)
    if not table or not table.get("data"):
        return None
    fields = field_names(table)
    col = column_index(fields, QUOTE_FIELDS, "MI_INDEX 每日收盤行情")
    quotes = [
        StockQuote(
            code=str(r[col["證券代號"]]).strip(),
            name=str(r[col["證券名稱"]]).strip(),
            volume=int_or_none(r[col["成交股數"]]),
            transactions=int_or_none(r[col["成交筆數"]]),
            value=int_or_none(r[col["成交金額"]]),
            open=decimal_or_none(r[col["開盤價"]]),
            high=decimal_or_none(r[col["最高價"]]),
            low=decimal_or_none(r[col["最低價"]]),
            close=decimal_or_none(r[col["收盤價"]]),
            direction=strip_tags(r[col["漲跌(+/-)"]]),
            change_points=decimal_or_none(r[col["漲跌價差"]]),
            pe=decimal_or_none(r[col["本益比"]]),
        )
        for r in same_width(table["data"], fields, "MI_INDEX 每日收盤行情")
    ]
    title = str(table.get("title") or "")
    group = _GROUP_RE.search(title)
    return QuoteTable(date=str(resp.get("date") or date), title=title, group=group.group(1) if group else "",
                      quotes=quotes)


def market_breadth(client: TWSEAPIClient, date: str = "") -> BreadthDay | None:
    """How many securities rose, fell and stood still on ``date`` (YYYYMMDD, "" = latest), or None on a non-trading day
    and before TWSE published it (``BREADTH_SINCE``)."""
    resp = _fetch(client, "MS", date)
    if resp is None:
        return None
    source = f"MI_INDEX {BREADTH_TABLE}"
    table = next((t for t in resp.get("tables") or [] if BREADTH_TABLE in (t.get("title") or "")), None)
    if table is None:
        if date and date < BREADTH_SINCE:
            return None
        raise UpstreamFormatError(f"{source} 不在回應的 tables 中")
    fields = field_names(table)
    col = column_index(fields, ("類型", *BREADTH_SCOPES), source)
    cells = {str(r[col["類型"]]).strip(): r for r in same_width(table.get("data") or [], fields, source)}

    def count(kind: str, scope: str) -> tuple[int, int]:
        """A cell's number and the one in brackets, 0 without brackets: "5,948(54)" → (5948, 54)."""
        found = _COUNT_RE.fullmatch(str(cells[kind][col[scope]]).strip()) if kind in cells else None
        if found is None:
            raise UpstreamFormatError(f"{source} 找不到「{kind}」的家數：{table.get('data')}")
        return int(found[1].replace(",", "")), int((found[2] or "0").replace(",", ""))

    return BreadthDay(date=str(resp.get("date") or date), scopes=[
        Breadth(scope, *count("上漲(漲停)", scope), *count("下跌(跌停)", scope), unchanged=count("持平", scope)[0],
                untraded=count("未成交", scope)[0], incomparable=count("無比價", scope)[0])
        for scope in BREADTH_SCOPES])


def index_quotes(client: TWSEAPIClient, date: str = "") -> IndexBoard | None:
    """Every index table (type=IND) on ``date`` (YYYYMMDD, "" = latest), or None on a non-trading day."""
    resp = _fetch(client, "IND", date)
    if resp is None:
        return None
    tables = []
    for t in resp.get("tables") or []:
        title, rows = t.get("title"), t.get("data") or []
        if not title or not rows:
            continue  # IND also returns empty placeholder tables
        # The name column is 指數 or 報酬指數 — always the first one.
        source, fields = f"MI_INDEX 指數表「{title}」", field_names(t)
        col = column_index(fields, INDEX_FIELDS, source)
        note_at = fields.index("特殊處理註記") if "特殊處理註記" in fields else None
        tables.append(IndexTable(title=str(title), quotes=[
            IndexQuote(
                name=str(r[0]).strip(),
                close=decimal_or_none(r[col["收盤指數"]]),
                direction=strip_tags(r[col["漲跌(+/-)"]]),
                change_points=decimal_or_none(r[col["漲跌點數"]]),
                change_pct=decimal_or_none(r[col["漲跌百分比(%)"]]),
                note="" if note_at is None else str(r[note_at]).strip(),
            )
            for r in same_width(rows, fields, source)
        ]))
    return IndexBoard(date=str(resp.get("date") or date), tables=tables)
