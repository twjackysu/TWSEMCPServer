"""The checks a gateway makes on a reply before reading it, so every source fails the same way when its format changes.

Each raises ``UpstreamFormatError`` naming the source and showing the start of what came back.
"""

from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from utils.errors import UpstreamFormatError


def json_object(reply: Any, source: str) -> dict[str, Any]:
    """``reply`` if it is a JSON object."""
    if not isinstance(reply, dict):
        raise UpstreamFormatError(f"{source} 回應不是 JSON 物件：{str(reply)[:120]}")
    return reply


def first_table(reply: Any, source: str) -> dict[str, Any]:
    """The first of a TPEx website reply's ``tables``; {} when the list is empty."""
    tables = reply.get("tables") if isinstance(reply, dict) else None
    if not isinstance(tables, list):
        raise UpstreamFormatError(f"{source} 回應不再有 tables：{str(reply)[:120]}")
    return tables[0] if tables and isinstance(tables[0], dict) else {}


def same_width(rows: Iterable[Any], fields: Sequence[str], source: str) -> Iterator[Any]:
    """Each of ``rows``, checked to have one cell per field: a row of another length means shifted columns."""
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != len(fields):
            width = len(row) if isinstance(row, (list, tuple)) else 0
            raise UpstreamFormatError(f"{source} 資料列有 {width} 欄，欄位有 {len(fields)} 個：{str(row)[:200]}")
        yield row


def json_records(reply: Any, fields: Sequence[str], source: str) -> list[dict[str, Any]]:
    """An OpenAPI reply, which is a list of objects keyed by column name: checked to be one whose rows have every one
    of ``fields``. An empty list is a day without data, not a change."""
    if not isinstance(reply, list) or not all(isinstance(r, dict) for r in reply):
        raise UpstreamFormatError(f"{source} 回應不是資料列清單：{str(reply)[:120]}")
    for row in reply:
        missing = [f for f in fields if f not in row]
        if missing:
            raise UpstreamFormatError(f"{source} 欄位已變更，找不到 {missing}；目前欄位：{list(row)}")
    return reply
