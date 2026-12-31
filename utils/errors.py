"""Exceptions the data side raises for the tool layer to report.

utils/ cannot import fastmcp, so it cannot raise ToolError itself. ``toolkit.handle_api_errors``
turns ``InvalidArgument`` into ``ToolError`` with the message unchanged (no 查詢失敗 prefix): the
caller passed a bad argument, nothing failed upstream.
"""

import json
import re

import requests

from .constants import MSG_SOURCE_MAINTENANCE, MSG_SOURCE_PAGE

# A site saying that it is down for maintenance. "維護" alone is not enough: page footers credit who maintains the site.
_MAINTENANCE_RE = re.compile(r"維護(?:中|作業|時間|期間|公告)|(?:系統|網站|主機|例行|定期|停機)維護|under maintenance|maintenance mode",
                             re.IGNORECASE)


class InvalidArgument(ValueError):
    """A tool argument the caller has to change; the message says how."""


class UpstreamFormatError(ValueError):
    """An upstream answered in a shape a gateway does not recognize (a field renamed or gone).

    Raised instead of guessing, so the tool reports 查詢失敗 rather than misreading columns or
    claiming there is no data. The daily contract tests should catch the same change.
    """


class UpstreamNotJson(json.JSONDecodeError):
    """A body that is not JSON where JSON was asked for. Its text is the message alone, without the position the base
    class adds, which says nothing to a tool's caller."""

    def __str__(self) -> str:
        return self.msg


def page_message(body: bytes) -> str:
    """What to tell the caller about the web page a site answered with instead of data: that it is under maintenance only
    when the page says so, otherwise that nobody can tell from here."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        text = body.decode("cp950", errors="replace")  # TAIFEX's error pages, legacy MOPS
    return MSG_SOURCE_MAINTENANCE if _MAINTENANCE_RE.search(text) else MSG_SOURCE_PAGE


class DeadlineExceeded(TimeoutError):
    """A ``utils.deadline.time_budget`` ran out: the work stopped before its next request."""


class UpstreamUnavailable(requests.exceptions.ConnectionError):
    """A site's circuit is open (utils/circuit_breaker.py): the request was not sent.

    A ``ConnectionError`` because to every caller it is one — the upstream cannot be reached right
    now — and code that already treats connection failures as transient (the contract tests'
    ``*_or_skip`` helpers) handles it the same way.
    """
