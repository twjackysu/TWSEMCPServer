"""TWSE MIS getStockInfo: real-time quotes of listed and OTC securities during trading hours (the day's last ones after).

``GET https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=tse_2330.tw|otc_6488.tw&json=1&delay=0``::

    {"msgArray": [{"c": "2330", "n": "台積電", "ex": "tse", "d": "20261231", "t": "13:30:00", "z": "2150.0000",
                   "o": "2140.0000", "h": "2165.0000", "l": "2135.0000", "y": "2175.0000", "v": "17038",
                   "u": "2390.0000", "w": "1960.0000", "a": "2155.0000_2160.0000_…_", "f": "388_470_…_",
                   "b": "2150.0000_2145.0000_…_", "g": "119_279_…_", …},
                  {"tv": "-", "s": "-", "c": "", "z": "-"}], "rtcode": "0000", …}

z last price, o / h / l open, high, low, y the previous close, v volume in 張, u / w the price limits, a / f the five
best asks and their volumes, b / g the bids; "-" where there is none. A code that does not exist in the market its
prefix names (tse_ listed, otc_ OTC) is answered with a placeholder whose ``c`` is empty, which is left out here.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import List, Literal, Optional, Sequence, Tuple

from utils.api_client import TWSEAPIClient
from utils.errors import UpstreamFormatError
from utils.parse import decimal_or_none, int_or_none

from ..replies import json_object

MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
SOURCE = "MIS getStockInfo"
Market = Literal["tse", "otc"]


@dataclass(frozen=True)
class Quote:
    code: str
    name: str
    market: str                         # "tse" (上市) or "otc" (上櫃)
    date: str                           # YYYYMMDD
    time: str                           # HH:MM:SS of the last trade
    price: Optional[Decimal]            # None before the first trade
    open: Optional[Decimal]
    high: Optional[Decimal]
    low: Optional[Decimal]
    previous_close: Optional[Decimal]
    limit_up: Optional[Decimal]
    limit_down: Optional[Decimal]
    volume: Optional[int]               # 張
    asks: Tuple[Tuple[Decimal, Optional[int]], ...]  # (price, 張), best first, at most five
    bids: Tuple[Tuple[Decimal, Optional[int]], ...]


def _levels(prices, volumes) -> Tuple[Tuple[Decimal, Optional[int]], ...]:
    pairs = zip(str(prices or "").split("_"), str(volumes or "").split("_"), strict=False)
    return tuple((price, int_or_none(v)) for price, v in ((decimal_or_none(p), v) for p, v in pairs) if price is not None)


def realtime_quotes(client: TWSEAPIClient, market: Market, codes: Sequence[str]) -> List[Quote]:
    """The quotes of those ``codes`` that ``market`` has; the others are missing from the list. Raises
    ``UpstreamFormatError`` if the reply's shape or a quote's basic fields changed."""
    params = {"ex_ch": "|".join(f"{market}_{code}.tw" for code in codes), "json": 1, "delay": 0}
    items = json_object(client.fetch_json(MIS_URL, params=params), SOURCE).get("msgArray")
    if not isinstance(items, list):
        raise UpstreamFormatError(f"{SOURCE} 回應不再有 msgArray")
    quotes = []
    for q in items:
        if not q.get("c"):
            continue
        missing = [f for f in ("n", "ex", "z", "y") if f not in q]
        if missing:
            raise UpstreamFormatError(f"{SOURCE} 欄位已變更，找不到 {missing}；目前欄位：{sorted(q)}")
        quotes.append(Quote(
            code=str(q["c"]).strip(), name=str(q["n"] or "").strip(), market=str(q["ex"]), date=str(q.get("d") or ""),
            time=str(q.get("t") or ""), price=decimal_or_none(q["z"]), open=decimal_or_none(q.get("o")),
            high=decimal_or_none(q.get("h")), low=decimal_or_none(q.get("l")), previous_close=decimal_or_none(q["y"]),
            limit_up=decimal_or_none(q.get("u")), limit_down=decimal_or_none(q.get("w")), volume=int_or_none(q.get("v")),
            asks=_levels(q.get("a"), q.get("f")), bids=_levels(q.get("b"), q.get("g")),
        ))
    return quotes
