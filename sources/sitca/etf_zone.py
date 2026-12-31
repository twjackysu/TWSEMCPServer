"""SITCA ETF zone (www.sitca.org.tw/ROC/SITCA_ETF/): every member's domestic ETFs, basic information and monthly report.

Every domestic ETF of every SITCA member (both TWSE- and TPEx-listed, ~340 funds) is on these pages, keyed by 證券代號.
Each query page (``etf_info.aspx``, ``etf_statement.aspx``) is a form whose 查詢 button only builds a GET URL for the
result page in an iframe (``etf_info2.aspx``, ``etf_statement2.aspx``), so the result pages are read directly::

    <page>2.aspx?txtYM=YYYYMM&txtcomid=&txtfund=&txtemcode=<code>,&txtkeyword=&txtR1=1&txtR2=1

``txtemcode`` empty returns every ETF. ``txtYM`` must be one of the months in the query page's ``ddlYM`` select (the info
page only offers the latest month; the monthly reports go back to 2007-01). Months before about 2024 carry no 證券代號
("-" in every row), so a code finds nothing there; those months are queried by 基金統編 instead (``txtfund=<統編>,``),
which every month has. Futures-trust ETFs (期信, e.g. 00635U) and foreign-currency share codes (e.g. 00625K) are not
SITCA funds, so they are absent; a fund appears from its first monthly report. A request takes 2–4 s on their side.

The result is one grid (``GridView1``) inside a layout table, its header starting with 序號, a 合計 row at the end, amounts
with thousands separators. The 原幣 columns are 0 for funds in NT$, so only the 台幣 ones are read.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from utils.api_client import TWSEAPIClient
from utils.errors import UpstreamFormatError
from utils.mops import parse_html_table
from utils.parse import decimal_or_none

from ..columns import column_index
from ..replies import same_width
from .page import fetch_page, offered_months

BASE_URL = "https://www.sitca.org.tw/ROC/SITCA_ETF"
GRID_ID = "ctl00_ContentPlaceHolder1_GridView1"
INFO_FIELDS = ("證券代號", "證券簡稱", "經理公司", "基金名稱", "基金成立日期", "分類", "追蹤指數", "是否有發行 配息級別")
STATEMENT_FIELDS = (
    "證券代號", "證券簡稱", "基金統編", "基金名稱", "類型", "類型代號", "基金規模市場占有率", "單位淨值(台幣)",
    "基金規模(台幣)", "受益權單位數", "自然人受益人數", "法人受益人數", "總受益人數", "本月申購總金額(台幣)",
    "本月買回總金額(台幣)", "本月定期定額扣款筆數", "本月定期定額扣款戶數", "本月定期定額扣款金額(台幣)")


@dataclass(frozen=True)
class EtfInfo:
    code: str
    short_name: str     # 證券簡稱
    issuer: str         # 經理公司 "元大投信"
    fund_name: str      # 基金名稱
    inception: str      # 基金成立日期 YYYYMMDD
    category: str       # 分類 "上市ETF_國內成分證券ETF"
    index: str          # 追蹤指數
    distribution: str   # 是否有發行配息級別 "不分級別/分配(半年配)"


@dataclass(frozen=True)
class EtfMonth:
    """One share class of an ETF in one month. Amounts in NT$; a blank or "-" cell counts as 0."""
    code: str                  # "" in the months published without 證券代號
    short_name: str
    fund_id: str               # 基金統編
    fund_name: str
    share_class: str           # 類型 "不分級別"
    fund_class: str            # 類型代號 "AH11", which the holdings pages are queried by
    market_share: str          # 基金規模市場占有率 as published ("1.5%")
    nav: str                   # 單位淨值(台幣) as published
    scale: Decimal             # 基金規模
    units: Decimal             # 受益權單位數
    individuals: Decimal       # 自然人受益人數
    institutions: Decimal      # 法人受益人數
    holders: Decimal           # 總受益人數
    subscribed: Decimal        # 本月申購總金額
    redeemed: Decimal          # 本月買回總金額
    regular_count: Decimal     # 本月定期定額扣款筆數
    regular_accounts: Decimal  # 本月定期定額扣款戶數
    regular_amount: Decimal    # 本月定期定額扣款金額

    @property
    def net_flow(self) -> Decimal:
        return self.subscribed - self.redeemed


def _months(client: TWSEAPIClient, page: str) -> List[str]:
    return offered_months(fetch_page(client, f"{BASE_URL}/{page}"), "ddlYM", page)


def _rows(client: TWSEAPIClient, page: str, ym: str, fields: Sequence[str], code: str = "",
          fund_id: str = "") -> List[Dict[str, str]]:
    """The grid's data rows, each as {field: cell}."""
    params = {"txtYM": ym, "txtcomid": "", "txtfund": f"{fund_id}," if fund_id else "",
              "txtemcode": f"{code}," if code else "", "txtkeyword": "", "txtR1": "1", "txtR2": "1"}
    table = parse_html_table(fetch_page(client, f"{BASE_URL}/{page}", timeout=120, params=params), GRID_ID)
    if not table:
        raise UpstreamFormatError(f"投信投顧公會 {page} 找不到查詢結果表，頁面可能改版")
    header = [cell.strip() for cell in table[0]]
    col = column_index(header, ("序號", *fields), f"投信投顧公會 {page}")
    data = [r for r in table[1:] if r and r[0].strip().isdigit()]  # leaves out the 合計 row and "no data" lines
    return [{f: r[col[f]].strip() for f in fields} for r in same_width(data, header, f"投信投顧公會 {page}")]


def _code(cell: str) -> str:
    return "" if cell == "-" else cell


def _amount(cell: str) -> Decimal:
    return decimal_or_none(cell) or Decimal(0)


def etf_infos(client: TWSEAPIClient) -> List[EtfInfo]:
    """Every ETF's basic information; funds without a 證券代號 yet are left out."""
    ym = _months(client, "etf_info.aspx")[0]
    return [EtfInfo(*(r[f] for f in INFO_FIELDS)) for r in _rows(client, "etf_info2.aspx", ym, INFO_FIELDS)
            if _code(r["證券代號"])]


def report_months(client: TWSEAPIClient) -> List[str]:
    """The YYYYMM months with a monthly report, newest first."""
    return _months(client, "etf_statement.aspx")


def monthly_report(client: TWSEAPIClient, ym: str, code: str = "", fund_id: str = "") -> List[EtfMonth]:
    """The monthly report of ``ym`` (one of ``report_months``) for one ETF, by ``code`` or by ``fund_id`` (基金統編, the
    only way in months without codes), or for every ETF. A fund with several share classes has a row per class."""
    return [EtfMonth(
        code=_code(r["證券代號"]), short_name=r["證券簡稱"], fund_id=r["基金統編"], fund_name=r["基金名稱"],
        share_class=r["類型"], fund_class=r["類型代號"], market_share=r["基金規模市場占有率"], nav=r["單位淨值(台幣)"],
        scale=_amount(r["基金規模(台幣)"]), units=_amount(r["受益權單位數"]), individuals=_amount(r["自然人受益人數"]),
        institutions=_amount(r["法人受益人數"]), holders=_amount(r["總受益人數"]),
        subscribed=_amount(r["本月申購總金額(台幣)"]), redeemed=_amount(r["本月買回總金額(台幣)"]),
        regular_count=_amount(r["本月定期定額扣款筆數"]), regular_accounts=_amount(r["本月定期定額扣款戶數"]),
        regular_amount=_amount(r["本月定期定額扣款金額(台幣)"]),
    ) for r in _rows(client, "etf_statement2.aspx", ym, STATEMENT_FIELDS, code, fund_id)]


def etf_month(client: TWSEAPIClient, ym: str, code: str) -> Optional[EtfMonth]:
    """``code``'s row in the report of ``ym``, or None (not a SITCA fund, or a month without codes)."""
    return next(iter(monthly_report(client, ym, code=code)), None)
