"""MOPS t05st09_2: 股利分派情形 — one company's dividend distributions over a range of years.

``POST https://mops.twse.com.tw/mops/api/t05st09_2`` with ``{"companyId", "dataType": "2", "firstYear", "lastYear" (ROC),
"queryType": "1" (the year the board resolved) or "2" (the year the dividend belongs to)}``. Reply::

    {"marketName": "上市公司", "companyAbbreviation": "台積電",
     "commonStock": {"titles": [{"main": "決議（擬議）進度"}, {"main": "股利所屬年（季）度"}, …, {"main": "股東配發內容",
                     "sub": [{"main": "盈餘分配之現金股利（元/股）"}, …]}, …],
                     "data": [["董事會決議", "114年第4季", "114/10/01~114/12/31", 1, "115/02/10", "不適用", …,
                               "505,743,990,228", …, "6.00003573", "0.0", "0.0", …, "0.0", "0.0", "0.0", …], …]},
     "specialStock": {"titles": [{"main": "特別股代號/名稱"}, …the same…], "data": [["2882A 國泰特", …], …]}}

21 columns (22 for preferred stock), newest first; a class without distributions keeps its titles with an empty
``data``. Companies paying quarterly have a row per quarter. Cells may hold HTML (the articles of association link).
"""

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional

from utils.api_client import TWSEAPIClient
from utils.mops import leaf_titles, mops_post

from ..columns import column_index
from ..replies import same_width

SOURCE = "t05st09_2"
YearType = Literal["dividend", "board"]  # QUERY_TYPES
QUERY_TYPES = {"dividend": "2", "board": "1"}
PREFERRED_NAME = "特別股代號/名稱"
# The published columns this gateway keeps, in the order the tool shows them.
COLUMNS = (
    "決議（擬議）進度",
    "股利所屬年（季）度",
    "董事會決議（擬議）股利分派日",
    "股東會日期",
    "本期淨利（淨損）（元）",
    "盈餘分配之現金股利（元/股）",
    "法定盈餘公積發放之現金（元/股）",
    "資本公積發放之現金（元/股）",
    "盈餘轉增資配股（元/股）",
    "法定盈餘公積轉增資配股（元/股）",
    "資本公積轉增資配股（元/股）",
)
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Dividend:
    stock: str               # "2882A 國泰特" for preferred stock, "" for common stock
    values: Dict[str, str]   # COLUMNS → the value as published, without HTML ("114年第4季", "6.00003573", "不適用")


@dataclass(frozen=True)
class DividendHistory:
    name: str                    # companyAbbreviation
    common: List[Dividend]       # newest first
    preferred: List[Dividend]


def _section(section: Optional[Dict[str, Any]], preferred: bool) -> List[Dividend]:
    data = (section or {}).get("data") or []
    if not data:
        return []
    names = leaf_titles((section or {}).get("titles") or [])
    col = column_index(names, COLUMNS + ((PREFERRED_NAME,) if preferred else ()), SOURCE)

    def text(row, name: str) -> str:
        return _TAG_RE.sub("", str(row[col[name]])).strip()

    return [Dividend(stock=text(r, PREFERRED_NAME) if preferred else "", values={c: text(r, c) for c in COLUMNS})
            for r in same_width(data, names, SOURCE)]


def dividend_history(client: TWSEAPIClient, code: str, first_year: int, last_year: int,
                     year_type: YearType = "dividend") -> Optional[DividendHistory]:
    """``code``'s distributions for the ROC years ``first_year`` to ``last_year``, counted by the year they belong to
    ("dividend") or the year the board resolved them ("board"); None when MOPS has no such company or years. Raises
    ``UpstreamFormatError`` if a column is gone or a row does not match the titles."""
    result = mops_post(client, SOURCE, {"companyId": code, "dataType": "2", "firstYear": str(first_year),
                                        "lastYear": str(last_year), "queryType": QUERY_TYPES[year_type]})
    if not result:
        return None
    return DividendHistory(name=str(result.get("companyAbbreviation") or "").strip(),
                           common=_section(result.get("commonStock"), preferred=False),
                           preferred=_section(result.get("specialStock"), preferred=True))
