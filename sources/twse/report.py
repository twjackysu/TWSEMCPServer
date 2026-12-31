"""What every report on www.twse.com.tw (``/rwd/zh/…``, ``/exchangeReport/…``) shares: the request and its ``stat``.

``GET <url>?response=json&…`` answers ``{"stat": "OK", …}`` with the rows in ``data`` (one table) or ``tables``, or
``{"stat": "很抱歉，沒有符合條件的資料!"}`` / ``{"stat": "查詢日期大於今日，請重新查詢!"}`` when it has nothing for the query.
Checked 2026-12-31 on the 17 reports the gateways read, each asked for something it has no data for: ``stat`` is always
there, and with OK so is ``data`` or ``tables`` (empty lists on some of them). A reply without them is therefore a
changed format, never "no data".
"""

from typing import Any

from utils.api_client import TWSEAPIClient
from utils.config import APIConfig
from utils.errors import UpstreamFormatError

from ..replies import json_object

OK = "OK"


def fetch_report(client: TWSEAPIClient, url: str, source: str, cache_ttl: float,
                 timeout: float = APIConfig.DEFAULT_TIMEOUT, **params: str) -> dict[str, Any]:
    """The reply, whatever its ``stat`` says. Empty ``params`` are left out (no ``date`` = the latest day)."""
    query = {"response": "json", **{name: value for name, value in params.items() if value}}
    reply = json_object(client.fetch_json(url, params=query, timeout=timeout, cache_ttl=cache_ttl), source)
    stat = reply.get("stat")
    if not stat or (stat == OK and not any(isinstance(reply.get(key), list) for key in ("data", "tables"))):
        raise UpstreamFormatError(f"{source} 回應不再有 stat／data：{str(reply)[:120]}")
    return reply


def found_report(client: TWSEAPIClient, url: str, source: str, cache_ttl: float, **params: str) -> dict[str, Any] | None:
    """The reply, or None when TWSE says it has nothing for the query."""
    reply = fetch_report(client, url, source, cache_ttl, APIConfig.DEFAULT_TIMEOUT, **params)
    return reply if reply["stat"] == OK else None
