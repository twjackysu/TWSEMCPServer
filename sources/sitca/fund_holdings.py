"""SITCA 基金投資明細 (www.sitca.org.tw/ROC/Industry/): what every fund holds — IN2629.aspx the ten largest positions each
month (since 2021-08), IN2630.aspx every position above 1% of net assets each quarter (since 2021-09).

Both are ASP.NET postback forms. Changing the period select posts the form back (``__EVENTTARGET`` = ddlQ_YM) and the
server rebuilds it for that period; querying any period but the default one without that step silently returns the first
issuer's funds instead. So a query is GET → period postback → query, each POST carrying the previous reply's hidden
fields (``__VIEWSTATE`` …) and only the fields the page leaves enabled. No cookie is needed, so all three requests are
cacheable. Querying by 類型代號 (the class SITCA files a fund under, e.g. AH11) returns every issuer's funds of that class.

The result table has no id, closes ``<td>`` with ``</th>`` in its header and spans the fund name over that fund's rows
(rowspan); a two-cell 合計 row follows the last. Rows carry fund names, not 證券代號, some followed by a disclaimer: "… ETF基金 (本基金之配息來源可能為…)". The ETF
zone writes a multi-currency fund once per share class, "…指數基金-新台幣(配息)" (or, in older months, "…指數基金-新台幣"),
which is why names are compared through ``fund_name_key``.
"""

import re
from dataclasses import dataclass

from utils.api_client import TWSEAPIClient
from utils.errors import UpstreamFormatError
from utils.parse import float_or_none

from ..columns import column_index
from ..markup import cell_text
from .page import FIELD_PREFIX, fetch_page, offered_months

SOURCE = "投信投顧公會基金投資明細"
BASE_URL = "https://www.sitca.org.tw/ROC/Industry"
MONTHLY_PAGE = "IN2629.aspx"
QUARTERLY_PAGE = "IN2630.aspx"
NAME, RANK, KIND, SECURITY_CODE, SECURITY_NAME, AMOUNT, WEIGHT = (
    "基金名稱", "名次", "標的種類", "標的代號 或 Bloomberg Isin Code", "標的名稱", "金額", "占基金淨資產價值 之比例(%)")
FIELDS = (NAME, KIND, SECURITY_CODE, SECURITY_NAME, AMOUNT, WEIGHT)  # and RANK on the monthly page

TOTAL_LABEL = "合計"  # of the fund above it

_HIDDEN_RE = re.compile(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"')
_ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL_RE = re.compile(r"<td([^>]*)>(.*?)</t[dh]>", re.S)
_DISCLAIMER_RE = re.compile(r"\s+[（(].*$", re.S)
_SHARE_CLASS_RE = re.compile(r"-(?:新台幣|新臺幣|台幣|美元|人民幣|日圓|日幣|澳幣)(?:[（(][^)）]*[)）])?$")


@dataclass(frozen=True)
class Holding:
    rank: str                 # 名次; "" on the quarterly page
    kind: str                 # 標的種類 "國內上市", "政府公債"
    code: str                 # a Taiwan code, or an ISIN / Bloomberg code
    name: str
    amount: float | None   # NT$
    weight: float | None   # % of net assets
    weight_text: str          # the same as published ("57.35")


def _page(quarterly: bool) -> str:
    return QUARTERLY_PAGE if quarterly else MONTHLY_PAGE


def holding_periods(client: TWSEAPIClient, quarterly: bool = False) -> list[str]:
    """The YYYYMM periods with holdings, newest first (quarter-end months when ``quarterly``)."""
    page = _page(quarterly)
    return offered_months(fetch_page(client, f"{BASE_URL}/{page}"), "ddlQ_YM", page)


def fund_name_key(name: str) -> str:
    """Comparable fund name: disclaimer and share-class suffix removed, whitespace dropped."""
    name = _DISCLAIMER_RE.sub("", name.strip())
    return re.sub(r"\s", "", _SHARE_CLASS_RE.sub("", name))


def _table(html: str) -> tuple[list[str], dict[str, list[list[str]]]]:
    """(header, {fund name: its rows}) of a result page, a row one cell short belonging to the fund above it; the rows
    are without the fund name."""
    start = html.find("DTHeader")
    if start < 0:
        return [], {}
    table = html[html.rfind("<table", 0, start):]
    table = table[: table.find("</table>")]

    def clean(cell: str) -> str:
        return cell_text(cell)

    header: list[str] = []
    funds: dict[str, list[list[str]]] = {}
    current = None
    for row in _ROW_RE.findall(table):
        cells = [clean(c) for _attrs, c in _CELL_RE.findall(row)]
        if not cells:
            continue
        if not header:
            header = cells
        elif len(cells) == len(header):
            current = cells[0]
            funds.setdefault(current, []).append(cells[1:])
        elif len(cells) == len(header) - 1 and current is not None:
            funds[current].append(cells)
        elif cells[0] != TOTAL_LABEL:
            raise UpstreamFormatError(f"{SOURCE} 資料列有 {len(cells)} 欄，表頭有 {len(header)} 欄：{str(cells)[:200]}")
    return header, funds


def parse_holdings(html: str) -> dict[str, list[Holding]] | None:
    """{fund name as published: its holdings in the page's order}, None for a page without a result table. Raises
    ``UpstreamFormatError`` if a column is gone or a row does not match the header."""
    header, funds = _table(html)
    if not header:
        return None
    names = header[1:]  # the rows come without the fund name
    column_index(header, FIELDS, SOURCE)
    kind, code, name, amount, weight = (names.index(f) for f in FIELDS[1:])
    rank = names.index(RANK) if RANK in names else None
    return {fund: [Holding(
        rank="" if rank is None else r[rank], kind=r[kind], code=r[code], name=r[name], amount=float_or_none(r[amount]),
        weight=float_or_none(r[weight]), weight_text=r[weight],
    ) for r in rows] for fund, rows in funds.items()}


def holdings_by_class(client: TWSEAPIClient, ym: str, fund_class: str,
                      quarterly: bool = False) -> dict[str, list[Holding]] | None:
    """The holdings of every fund of one SITCA class (類型代號) in ``ym`` (one of ``holding_periods``), by fund name;
    None when the query gives no result table."""
    url = f"{BASE_URL}/{_page(quarterly)}"

    def post(previous: str, form: dict[str, str]) -> str:
        return fetch_page(client, url, timeout=120, method="POST", data={**dict(_HIDDEN_RE.findall(previous)), **form})

    by_class = {FIELD_PREFIX + "ddlQ_YM": ym, FIELD_PREFIX + "rdo1": "rbClass"}
    period_page = post(fetch_page(client, url),
                       {"__EVENTTARGET": FIELD_PREFIX + "ddlQ_YM", "__EVENTARGUMENT": "", **by_class})
    return parse_holdings(post(period_page, {
        **by_class, FIELD_PREFIX + "ddlQ_Class": fund_class, FIELD_PREFIX + "BtnQuery": "查詢"}))
