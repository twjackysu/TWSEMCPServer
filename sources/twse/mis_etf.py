"""TWSE MIS "ETF發行單位變動及淨值揭露專區": every ETF's units outstanding, estimated NAV and premium, today.

``GET https://mis.twse.com.tw/stock/data/all_etf.txt`` (JSON; ~360 ETFs, listed and OTC, futures-trust ETFs included)::

    {"a1": [{"msgArray": [{"a": "00693U", "b": "街口標普高盛黃豆ER…基金", "c": 36166000.0, "d": 0.0, "e": 23.04,
                           "f": 23.06, "g": -0.09, "h": 22.91, "i": "20261231", "j": "16:24:30", "k": "3"}, …],
             "refURL": "…"}, …]}

One group per issuer, which pushes its ETFs in the format TWSE specifies (介接格式說明 v1.5): a 代號, b 名稱, c 已發行
受益權單位數, d 與前日單位數差異, e 成交價, f 預估淨值, g 預估折溢價(%), h 前一營業日淨值 ("未結出" before it is struck),
i 資料日期, j 資料時間, k 標的類型. Values come as numbers or strings depending on the issuer.
"""

from dataclasses import dataclass
from typing import List, Optional

from utils.api_client import TWSEAPIClient
from utils.errors import UpstreamFormatError
from utils.parse import float_or_none

from ..replies import json_object

MIS_ALL_ETF_URL = "https://mis.twse.com.tw/stock/data/all_etf.txt"
# Issuers refresh the estimated NAV every ~15 s during trading hours.
CACHE_TTL = 30
SOURCE = "MIS all_etf.txt"
FIELDS = "abcdefghij"


@dataclass(frozen=True)
class EtfNav:
    code: str
    name: str
    units: Optional[float]       # 已發行受益權單位數
    change: Optional[float]      # units created (+) or redeemed (-) since the day before
    price: Optional[float]
    est_nav: Optional[float]     # 預估淨值
    premium: Optional[float]     # 預估折溢價 %, negative = discount
    prior_nav: Optional[float]   # 前一營業日淨值; None before it is struck
    prior_nav_text: str          # the same as published ("112.0600", "未結出")
    date: str                    # YYYYMMDD
    time: str                    # HH:MM:SS

    @property
    def scale(self) -> Optional[float]:
        """Fund size in NT$: units × the prior NAV (the estimated one before that is struck)."""
        nav = self.prior_nav if self.prior_nav is not None else self.est_nav
        return self.units * nav if self.units is not None and nav is not None else None


def etf_navs(client: TWSEAPIClient) -> List[EtfNav]:
    """Every ETF in the feed, issuer by issuer. Raises ``UpstreamFormatError`` if the groups or fields changed."""
    groups = json_object(client.fetch_json(MIS_ALL_ETF_URL, cache_ttl=CACHE_TTL), SOURCE).get("a1")
    if not isinstance(groups, list):
        raise UpstreamFormatError(f"{SOURCE} 不再有 a1 群組")
    items = [item for group in groups for item in group.get("msgArray") or [] if str(item.get("a", "")).strip()]
    # One issuer leaving a field out must not take the others down; a field no issuer sends has been renamed.
    missing = [f for f in FIELDS if items and not any(f in item for item in items)]
    if missing or (groups and not items and any(group.get("msgArray") for group in groups)):
        raise UpstreamFormatError(f"{SOURCE} 欄位已變更，找不到 {missing or ['a']}")
    return [EtfNav(
        code=str(item["a"]).strip(), name=str(item.get("b", "")).strip(), units=float_or_none(item.get("c")),
        change=float_or_none(item.get("d")), price=float_or_none(item.get("e")), est_nav=float_or_none(item.get("f")),
        premium=float_or_none(item.get("g")), prior_nav=float_or_none(item.get("h")),
        prior_nav_text=str(item.get("h", "")).strip(), date=str(item.get("i", "")).strip(),
        time=str(item.get("j", "")).strip(),
    ) for item in items]
