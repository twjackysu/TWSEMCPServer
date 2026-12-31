"""Shared helpers for 公開資訊觀測站 (MOPS) endpoints.

MOPS has no public API docs. Its 2024+ SPA front end (mops.twse.com.tw) calls two kinds of
backend, and each page's form field names live in that page's JS chunk
(``https://mops.twse.com.tw/mops/assets/<pageId>.js``, action ``{apiName, type}``):

- ``type: "base"`` → ``POST /mops/api/<apiName>`` with a JSON body. Replies
  ``{"code": 200, "message": "查詢成功", "result": {...}}``; on failure ``code`` is
  500 (bad parameters, e.g. unknown company) or 406 (查無相符資料) and ``result`` is null.
- ``type: "twse"`` → the legacy site: ``POST mopsov.twse.com.tw/mops/web/<apiName>``,
  form-encoded, returning an HTML fragment.

Result tables come as ``titles`` (a tree of ``{"main", "sub"}`` headers, with grouped
columns nested under ``sub``) plus ``data`` / ``reportList`` rows whose width equals the
number of leaf headers.
"""

from collections.abc import Sequence
from typing import Any, Literal

from .api_client import TWSEAPIClient
from .errors import InvalidArgument, UpstreamFormatError

MOPS_API_BASE = "https://mops.twse.com.tw/mops/api"
MOPS_LEGACY_BASE = "https://mopsov.twse.com.tw/mops/web"

# MOPS data changes at most when a company files; past periods never do. Caching for a
# few minutes lets a prompt that calls several statement/revenue tools for the same company
# (or a multi-month revenue range repeated by another user) skip MOPS entirely, which also
# keeps us clear of MOPS's anti-crawling throttle.
MOPS_CACHE_TTL = 600

# Every legacy ajax_* page is submitted with these hidden form fields (the SPA's
# ``hideTheKey``); without them the old site answers with an empty shell page.
MOPS_LEGACY_HIDDEN_FIELDS = {"encodeURIComponent": "1", "step": "1", "firstin": "1", "off": "1"}


# The markets a page is queried by (TYPEK / marketKind).
Market = Literal["sii", "otc", "rotc", "pub"]
MARKETS: dict[str, str] = {"sii": "上市", "otc": "上櫃", "rotc": "興櫃", "pub": "公開發行"}


class MopsQueryError(Exception):
    """MOPS answered, but with a non-200 ``code`` (bad parameters or no matching data)."""

    def __init__(self, code: Any, message: str):
        super().__init__(f"MOPS 回應 code={code}: {message}")
        self.code = code
        self.message = message


def to_roc_year(year: str) -> int:
    """Accept a western (2025) or ROC (114) year string and return the ROC year."""
    text = str(year).strip()
    value = int(text) if text.isdecimal() else 0
    value = value - 1911 if value > 1911 else value
    if not 1 <= value <= 300:
        raise InvalidArgument(f"年度必須是西元（例如 2025）或民國（例如 114）（收到 {year!r}）")
    return value


def report_month(year: str, month: str) -> tuple[int, int] | None:
    """(ROC year, month) of a page queried by both, None when both are "" (its latest month).

    ``InvalidArgument`` when only one is given or the month is not 1–12.
    """
    if not year and not month:
        return None
    if not year or not month:
        raise InvalidArgument("請同時指定 year 與 month，或兩者都留空查詢最新月份")
    return to_roc_year(year), month_number(month)


def month_number(month: str) -> int:
    """"9" or "09" → 9; ``InvalidArgument`` when it is not 1–12."""
    value = int(month) if month.isdecimal() else 0
    if not 1 <= value <= 12:
        raise InvalidArgument(f"month 必須是 1～12（收到 {month!r}）")
    return value


def report_form(code: str, roc_year: int | None, **period: int | str | None) -> dict[str, str]:
    """The body asking for one company's report: that of ``roc_year`` and one ``period`` (``month=`` or ``season=``),
    or the latest one when either is None."""
    (unit, value), = period.items()
    latest = roc_year is None or value is None
    return {"companyId": code, "dataType": "1" if latest else "2", "year": "" if latest else str(roc_year),
            unit: "" if latest else str(value), "subsidiaryCompanyId": ""}


def _is_answer(reply: Any) -> bool:
    """``cache_if``: MOPS answered the query, with data (200) or that it has none (406)."""
    return isinstance(reply, dict) and str(reply.get("code")) in ("200", "406")


def mops_post(client: TWSEAPIClient, api_name: str, body: dict[str, Any]) -> dict[str, Any] | None:
    """POST ``body`` to ``/mops/api/<api_name>`` and return ``result``.

    Returns None when MOPS says there is simply no data (code 406). Any other non-200
    code raises ``MopsQueryError`` so the tool reports the upstream message instead of a
    misleading "no data", and is not cached: MOPS reports its own failures with HTTP 200 and code 500.
    """
    resp = client.fetch_json(f"{MOPS_API_BASE}/{api_name}", json_body=body, cache_ttl=MOPS_CACHE_TTL,
                             cache_if=_is_answer)
    if not isinstance(resp, dict):
        raise UpstreamFormatError(f"MOPS {api_name} 回應格式非預期: {type(resp).__name__}")
    code = str(resp.get("code"))
    if code == "200":
        return resp.get("result")
    if code == "406":
        return None
    raise MopsQueryError(resp.get("code"), str(resp.get("message", "")))


def mops_legacy_post(client: TWSEAPIClient, api_name: str, form: dict[str, Any], known_by: Sequence[str]) -> str:
    """POST a form to the legacy ``mopsov`` site and return the decoded HTML.

    ``known_by``: texts of which every real reply of this page holds at least one (a column's name, its "no data"
    sentence). A page with none of them (maintenance, access restricted; served with HTTP 200) is returned for the
    gateway to report but not cached, so the next call asks again.
    """
    marks = [text.encode() for text in known_by]
    body = client.fetch_bytes(
        f"{MOPS_LEGACY_BASE}/{api_name}",
        method="POST",
        data={**MOPS_LEGACY_HIDDEN_FIELDS, **form},
        cache_ttl=MOPS_CACHE_TTL,
        cache_if=lambda page: any(mark in page for mark in marks),
    )
    return body.decode("utf-8", errors="replace")


def flatten_titles(titles: list[dict[str, Any]], prefix: str = "") -> list[str]:
    """Flatten MOPS's nested header tree into one label per data column.

    ``[{"main": "114年第2季", "sub": [{"main": "金額"}, {"main": "%"}]}]`` becomes
    ``["114年第2季 金額", "114年第2季 %"]`` — the same order as the row cells.
    """
    labels: list[str] = []
    for node in titles or []:
        name = str(node.get("main", "")).strip()
        full = f"{prefix} {name}".strip() if prefix else name
        subs = node.get("sub") or []
        if subs:
            labels.extend(flatten_titles(subs, full))
        else:
            labels.append(full)
    return labels


def leaf_titles(titles: list[dict[str, Any]]) -> list[str]:
    """Leaf header names without their group prefix (for looking columns up by name)."""
    labels: list[str] = []
    for node in titles or []:
        subs = node.get("sub") or []
        if subs:
            labels.extend(leaf_titles(subs))
        else:
            labels.append(str(node.get("main", "")).strip())
    return labels
