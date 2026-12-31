"""TPEx insti/qfii: 僑外資及陸資持股比例排行表 — every OTC stock's foreign shareholding on one day, ranked by ratio.

``GET https://www.tpex.org.tw/www/zh-tw/insti/qfii?date=2025/01/03&response=json`` (no ``date`` = the latest day;
2005-01-03 has no rows, 2010-01-04 has). Reply::

    {"stat": "ok", "date": "20250103", "tables": [{"title": "櫃檯買賣股票僑外資及陸資持股比例排行表",
      "fields": ["排行", "代號", "名稱", "發行股數(A)", "僑外資及陸資尚可投資股數B=A*F-C", "僑外資及陸資持有股數(C)",
                 "僑外資及陸資尚可投資比率(D=B/A)", "僑外資及陸資持股比率(E=C/A)", "法令投資上限比率(F)", "備註"],
      "data": [["1", "8455", "大拓-KY", "25,219,056", "3,059,750", "22,159,306", "12.13%", "87.86%", "100%", ""], ...]}]}

The three ratios carry a percent sign ("87.86%", "100%"); 備註 is "已達上限", "禁止投資" or empty. A day without
trading has no rows. Same fields checked 2010–2026.
"""

from dataclasses import dataclass
from decimal import Decimal

from utils.api_client import TWSEAPIClient
from utils.parse import decimal_or_none, int_or_none

from ..caching import day_cache_ttl
from ..columns import column_index, field_names
from ..replies import same_width
from .report import found_report

QFII_URL = "https://www.tpex.org.tw/www/zh-tw/insti/qfii"
SOURCE = "insti/qfii"
FIELDS = ("排行", "代號", "名稱", "發行股數(A)", "僑外資及陸資尚可投資股數B=A*F-C", "僑外資及陸資持有股數(C)",
          "僑外資及陸資尚可投資比率(D=B/A)", "僑外資及陸資持股比率(E=C/A)", "法令投資上限比率(F)", "備註")


@dataclass(frozen=True)
class OtcForeignHolding:
    rank: int | None               # 排行 by 持股比率
    code: str
    name: str
    issued_shares: int | None      # 發行股數(A)
    available_shares: int | None   # 僑外資及陸資尚可投資股數 B = A × F − C
    held_shares: int | None        # 僑外資及陸資持有股數(C)
    available_pct: Decimal | None  # 尚可投資比率 D = B / A (%), published "12.13%"
    held_pct: Decimal | None       # 持股比率 E = C / A (%)
    limit_pct: Decimal | None      # 法令投資上限比率 F (%)
    note: str                         # 備註: 已達上限, 禁止投資, ""


@dataclass(frozen=True)
class OtcForeignHoldingDay:
    date: str                         # the day TPEx answered for, YYYYMMDD
    holdings: list[OtcForeignHolding]  # in TPEx's rank order


def _percent(value) -> Decimal | None:
    """"87.86%" → Decimal("87.86")."""
    return decimal_or_none(str(value).strip().removesuffix("%"))


def otc_foreign_holdings(client: TWSEAPIClient, date: str = "") -> OtcForeignHoldingDay | None:
    """Every OTC stock's foreign shareholding on ``date`` (YYYYMMDD; "" = latest day), or None when TPEx has none (not
    a trading day). Raises ``UpstreamFormatError`` if the reply's shape or columns changed."""
    found = found_report(client, QFII_URL, SOURCE, day_cache_ttl(date), date)
    if found is None:
        return None
    served, table = found
    fields = field_names(table)
    col = column_index(fields, FIELDS, SOURCE)
    holdings = []
    for r in same_width(table["data"], fields, SOURCE):
        holdings.append(OtcForeignHolding(
            rank=int_or_none(r[col["排行"]]),
            code=str(r[col["代號"]]).strip(),
            name=str(r[col["名稱"]]).strip(),
            issued_shares=int_or_none(r[col["發行股數(A)"]]),
            available_shares=int_or_none(r[col["僑外資及陸資尚可投資股數B=A*F-C"]]),
            held_shares=int_or_none(r[col["僑外資及陸資持有股數(C)"]]),
            available_pct=_percent(r[col["僑外資及陸資尚可投資比率(D=B/A)"]]),
            held_pct=_percent(r[col["僑外資及陸資持股比率(E=C/A)"]]),
            limit_pct=_percent(r[col["法令投資上限比率(F)"]]),
            note=str(r[col["備註"]]).strip(),
        ))
    return OtcForeignHoldingDay(date=served, holdings=holdings)
