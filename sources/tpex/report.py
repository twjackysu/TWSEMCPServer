"""What every report on www.tpex.org.tw (``/www/zh-tw/…``) shares: the request, its ``stat`` and its ``tables``.

``GET <url>?date=2025/01/03&response=json&…`` (no ``date`` = the latest day) answers
``{"stat": "ok", "date": "20250103", "tables": [{"fields": […], "data": [[…], …], …}]}``. Checked 2026-12-31 on the eight
reports the gateways read, each asked for a holiday, 1995 and 2027 (and an unknown type, sector or code): TPEx always
says ``ok`` and sends the first table with an empty ``data``. A reply without them is therefore a changed format, never
"no data". Its only other ``stat`` seen is bulletin/exDailyQ's "參數錯誤", which comes without tables.
"""

from typing import Any

from utils.api_client import TWSEAPIClient
from utils.date_helper import slash_date
from utils.errors import UpstreamFormatError

from ..replies import json_object

OK = "ok"


def checked_report(reply: Any, source: str) -> dict[str, Any]:
    """``reply`` if it is a report TPEx answered: ``stat`` ok and ``tables`` whose first one has a ``data`` list."""
    report = json_object(reply, source)
    tables = report.get("tables")
    if (report.get("stat") != OK or not isinstance(tables, list) or not tables or not isinstance(tables[0], dict)
            or not isinstance(tables[0].get("data"), list)):
        raise UpstreamFormatError(f"{source} 回應不再是 stat ok 加上 tables／data：{str(report)[:200]}")
    return report


def fetch_report(client: TWSEAPIClient, url: str, source: str, cache_ttl: float, date: str = "",
                 **params: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """(the reply, its first table) for ``date`` (YYYYMMDD; "" = the latest day). The table's ``data`` is empty when TPEx
    has nothing for the query. Raises ``UpstreamFormatError`` if the reply is not one of TPEx's reports."""
    query = {**params, **({"date": slash_date(date)} if date else {}), "response": "json"}
    report = checked_report(client.fetch_json(url, params=query, cache_ttl=cache_ttl), source)
    return report, report["tables"][0]


def found_report(client: TWSEAPIClient, url: str, source: str, cache_ttl: float, date: str = "",
                 **params: str) -> tuple[str, dict[str, Any]] | None:
    """(the day TPEx answered for, YYYYMMDD; its first table), or None when TPEx has no rows for the query."""
    report, table = fetch_report(client, url, source, cache_ttl, date, **params)
    return (str(report.get("date") or ""), table) if table["data"] else None
