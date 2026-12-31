"""One day's per-stock records: narrowed to a stock code and / or a name keyword, then listed."""

from collections.abc import Callable, Sequence
from typing import Protocol, TypeVar

from utils import format_titled_list


class Stock(Protocol):
    """Any gateway record of one security."""

    @property
    def code(self) -> str: ...

    @property
    def name(self) -> str: ...


S = TypeVar("S", bound=Stock)


def select_stocks(rows: Sequence[S], stock_no: str = "", name: str = "") -> list[S]:
    """The rows of ``stock_no`` whose name contains ``name``; an empty argument does not filter."""
    return [r for r in rows if (not stock_no or r.code == stock_no) and name in r.name]


def format_stock_list(
    rows: Sequence[S],
    title: str,
    line: Callable[[S], str],
    limit: int,
    offset: int,
    *,
    stock_no: str,
    name: str,
    data_type: str,
    note: str = "",
    preface: str = "",
) -> str:
    """``format_titled_list`` of the selected rows, or a 查無 reply saying which argument matched nothing.

    ``data_type`` completes "查無股票代號 2330 在 …", e.g. "20250103 的收盤行情".
    """
    if not rows:
        return f"查無 {data_type}"
    of_code = select_stocks(rows, stock_no)
    if not of_code:
        return f"查無股票代號 {stock_no} 在 {data_type}"
    found = select_stocks(of_code, name=name)
    if not found:
        return f"查無名稱包含「{name}」的股票在 {data_type}"
    return format_titled_list(found, title, line, limit, offset, data_type=data_type, note=note, preface=preface)
