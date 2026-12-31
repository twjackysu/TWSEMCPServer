"""ajax_t05st11: 背書保證與資金貸放餘額 — one company's lending and guarantee balances (own and subsidiaries') of a month.

Legacy MOPS page: ``POST mopsov.twse.com.tw/mops/web/ajax_t05st11`` with ``co_id`` and either ``isnew=true`` (the latest
month) or ``isnew=false`` with ``year`` (ROC) and ``month`` (zero-padded). The reply is HTML whose tables have no ids::

    本資料由 (上市公司) 台積電 公司提供
    民國115年11月 | 單位：新台幣仟元
    是否有資金貸放餘額 | 本月 | 上月 | 最高限額                        本公司 …, 各子公司 …
    是否有背書保證資訊 | 本月增減金額 | 至本月份累計餘額 | 最高額度      本公司 …, 各子公司 …
    本公司與子公司間 有 背書保證資訊                                    本公司對子公司…, 子公司對本公司…
    是否有背書保證資訊 | 本月增減金額 | 至本月份累計餘額                本公司對大陸地區 …, 各子公司對大陸地區 …

The rows' first cells are sentences (各子公司 有 資金貸放餘額) and the amounts have thousands separators; all of it is
kept as published. A month without a filing is a page saying 查無資料, an unknown company one saying 9999 之公司不存在！.
"""

from utils.api_client import TWSEAPIClient
from utils.errors import UpstreamFormatError
from utils.mops import mops_legacy_post

from ..markup import parse_html_tables
from .legacy import UNEXPECTED_PAGE

NO_DATA_TEXTS = ("查無資料", "公司不存在")
LENDING, GUARANTEES = "是否有資金貸放餘額", "是否有背書保證資訊"  # what heads the first column of the two main tables

Table = list[list[str]]  # rows of cells


def lending_and_guarantees(client: TWSEAPIClient, code: str, period: tuple[int, int] | None = None) -> list[Table] | None:
    """The page's tables as published, for ``period`` (ROC year, month) or the latest month, or None when MOPS has
    none for ``code``. Raises ``UpstreamFormatError`` on a page without the two main tables (MOPS restricting access,
    or a redesign)."""
    form = {"co_id": code, "isnew": "true", "year": "", "month": ""}
    if period:
        form |= {"isnew": "false", "year": str(period[0]), "month": f"{period[1]:02d}"}
    html = mops_legacy_post(client, "ajax_t05st11", form, known_by=(LENDING, *NO_DATA_TEXTS))
    tables = [table for table in parse_html_tables(html) if table]
    if {LENDING, GUARANTEES} <= {row[0] for table in tables for row in table if row}:
        return tables
    if any(text in html for text in NO_DATA_TEXTS):
        return None
    raise UpstreamFormatError(UNEXPECTED_PAGE)
