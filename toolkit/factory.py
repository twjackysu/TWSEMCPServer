"""Tool specs and the factories that register them, for the many tools that need no custom code.

A module declares its simple tools as a list of specs and registers them in a loop; every rule
those tools share (fetch, filter, paginate, wording of the empty reply, the Args section of the
description) lives here once.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from fastmcp import FastMCP

from utils import (
    DEFAULT_DISPLAY_LIMIT,
    MSG_NO_DATA,
    TWSEAPIClient,
    format_code_records,
    format_list_response,
    has_meaningful_data,
)
from utils.types import DataFormatter, TWSEDataItem

from .decorators import handle_api_errors
from .params import Limit, Offset, StockCode


@dataclass(frozen=True)
class CompanyToolSpec:
    """A tool that returns one company's rows of a TWSE OpenAPI list, looked up by stock code."""

    endpoint: str
    name: str
    description: str
    # Noun in the reply when the company has no row (「查無…」) or several (「共有 N 筆…」)
    data_type: str = "資料"


@dataclass(frozen=True)
class ListToolSpec:
    """A tool that lists an endpoint's rows: optional ``name`` keyword filter, then pagination.

    ``description`` is the tool's docstring: ``summary`` plus a generated Args section (``name`` when
    ``filter_field`` is set, then ``limit`` / ``offset``), which FastMCP turns into the parameters' descriptions.
    """

    endpoint: str
    name: str
    summary: str
    # Header of the list reply ("共有 N 筆{label}：", with the list's 出表日期 when it has one)
    label: str
    # Noun in the reply when the source returns no rows at all
    empty_data_type: str
    # Renders one row (the Strategy)
    formatter: DataFormatter
    # Row field the ``name`` argument substring-filters on; None means no ``name`` argument
    filter_field: str | None = None
    # How the ``name`` argument is described to the model
    name_hint: str = "名稱關鍵字（選填）"
    # Applied to the source's rows before the name filter: repair them, drop the ones that say nothing, merge duplicates
    prepare: Callable[[Sequence[TWSEDataItem]], list[TWSEDataItem]] | None = None

    @property
    def description(self) -> str:
        lines = [self.summary, "", "Args:"]
        if self.filter_field:
            lines.append(f"    name: {self.name_hint}")
        lines.append(f"    limit: 回傳筆數上限（預設 {DEFAULT_DISPLAY_LIMIT}）")
        lines.append("    offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）")
        return "\n".join(lines)


def with_values(*fields: str) -> Callable[[Sequence[TWSEDataItem]], list[TWSEDataItem]]:
    """A ``ListToolSpec.prepare`` that keeps the rows with a value (not blank, not N/A) in any of ``fields``."""
    return lambda rows: [row for row in rows if has_meaningful_data(row, list(fields))]


def dated(label: str, rows: Sequence[TWSEDataItem]) -> str:
    """``label`` with the 出表日期 that all ``rows`` share. TWSE stops updating some lists for months, which nothing in the
    rows themselves shows."""
    dates = {row.get("出表日期") for row in rows}
    return f"{label}（出表日期 {dates.pop()}）" if len(dates) == 1 and all(dates) else label


def create_company_tool(
    mcp: FastMCP,
    spec: CompanyToolSpec,
    client: TWSEAPIClient,
) -> Callable[[str], str]:
    """Register ``spec`` as a company lookup tool and return the registered function."""
    def tool_fn(code: StockCode) -> str:
        return format_code_records(client.fetch_company_data(spec.endpoint, code), code, spec.data_type, "公司代號")

    tool_fn.__name__ = spec.name
    decorated = handle_api_errors()(tool_fn)
    mcp.tool(name=spec.name, description=spec.description)(decorated)
    return decorated


def create_list_tool(
    mcp: FastMCP,
    spec: ListToolSpec,
    client: TWSEAPIClient,
) -> Callable[..., str]:
    """Register ``spec`` as a list tool and return the registered function."""
    def _render(data, filter_value: str, limit: int, offset: int) -> str:
        label = dated(spec.label, data)
        if spec.prepare:
            data = spec.prepare(data)
        if not data:
            return MSG_NO_DATA.format(data_type=spec.empty_data_type)
        if spec.filter_field and filter_value:
            data = [d for d in data if filter_value in (d.get(spec.filter_field) or "")]
        return format_list_response(data, label, spec.formatter, limit=limit, offset=offset)

    def with_name_filter(name: str = "", limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        return _render(client.fetch_data(spec.endpoint), name, limit, offset)

    def without_name_filter(limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        return _render(client.fetch_data(spec.endpoint), "", limit, offset)

    # The signature is the tool's schema: a `name` parameter only where the spec filters on a field.
    tool_fn: Callable[..., str] = with_name_filter if spec.filter_field else without_name_filter
    tool_fn.__name__ = spec.name
    tool_fn.__doc__ = spec.description
    decorated = handle_api_errors()(tool_fn)
    mcp.tool(name=spec.name)(decorated)
    return decorated
