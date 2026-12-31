"""What the SITCA pages share: fetching one, and the periods its month select offers.

Every page and result page is an ASP.NET form, so a reply without ``__VIEWSTATE`` is not one of them (a maintenance or
error page) and is not kept in the cache.
"""

import re
from typing import Any, List

from utils.api_client import TWSEAPIClient
from utils.errors import UpstreamFormatError
from utils.http_transport import BROWSER_USER_AGENT

HEADERS = {"User-Agent": BROWSER_USER_AGENT}
# Monthly data, published around the 10th business day of the next month.
CACHE_TTL = 6 * 3600
FIELD_PREFIX = "ctl00$ContentPlaceHolder1$"


def fetch_page(client: TWSEAPIClient, url: str, timeout: float = 60, **request: Any) -> str:
    """The page's HTML (``request``: ``params``, or ``data`` and ``method`` for a postback)."""
    body = client.fetch_bytes(url, headers=HEADERS, timeout=timeout, cache_ttl=CACHE_TTL,
                              cache_if=lambda html: b"__VIEWSTATE" in html, **request)
    return body.decode("utf-8", errors="replace")


def offered_months(html: str, select: str, page: str) -> List[str]:
    """The YYYYMM periods the ``select`` control of ``page`` offers, newest first."""
    found = re.search(rf'name="{re.escape(FIELD_PREFIX + select)}"[^>]*>(.*?)</select>', html, re.S)
    months = re.findall(r'<option[^>]*value="(\d{6})"', found.group(1)) if found else []
    if not months:
        raise UpstreamFormatError(f"投信投顧公會 {page} 找不到資料月份選單，頁面可能改版")
    return sorted(set(months), reverse=True)
