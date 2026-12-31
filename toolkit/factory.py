"""Tool specs and the factories that register them, for the many tools that need no custom code.

A module declares its simple tools as a list of specs and registers them in a loop; every rule
those tools share (fetch, filter, paginate, wording of the empty reply, the Args section of the
description) lives here once.
"""

from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence

from fastmcp import FastMCP

from utils import (
    TWSEAPIClient,
    MSG_NO_DATA,
    MSG_NO_DATA_FOR_CODE,
    DEFAULT_DISPLAY_LIMIT,
    format_list_response,
    format_properties_with_values_multiline,
    has_meaningful_data,
)
from utils.types import DataFormatter, TWSEDataItem

from .decorators import handle_api_errors
from .params import Limit, Offset, StockCode


@dataclass(frozen=True)
class CompanyToolSpec:
    """A tool that returns one company's row of a TWSE OpenAPI list, looked up by stock code."""

    endpoint: str
    name: str
    description: str
    # Noun in the "查無…" reply when the company has no row
    empty_data_type: str = "資料"


@dataclass(frozen=True)
class ListToolSpec:
    """A tool that lists an endpoint's rows: optional ``name`` keyword filter, then pagination.

    ``description`` is the tool's docstring: ``summary`` plus a generated Args section (``name`` when
    ``filter_field`` is set, then ``limit`` / ``offset``), which FastMCP turns into the parameters' descriptions.
    """

    endpoint: str
    name: str
    summary: str
    # Header of the list reply ("共有 N 筆{label}：")
    label: str
    # Noun in the reply when the source returns no rows at all
    empty_data_type: str
    # Renders one row (the Strategy)
    formatter: DataFormatter
    # Row field the ``name`` argument substring-filters on; None means no ``name`` argument
    filter_field: Optional[str] = None
    # How the ``name`` argument is described to the model
    name_hint: str = "名稱關鍵字（選填）"
    # Applied to the source's rows before the name filter: repair them, drop the ones that say nothing, merge duplicates
    prepare: Optional[Callable[[Sequence[TWSEDataItem]], List[TWSEDataItem]]] = None

    @property
    def description(self) -> str:
        lines = [self.summary, "", "Args:"]
        if self.filter_field:
            lines.append(f"    name: {self.name_hint}")
        lines.append(f"    limit: 回傳筆數上限（預設 {DEFAULT_DISPLAY_LIMIT}）")
        lines.append("    offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）")
        return "\n".join(lines)


def with_values(*fields: str) -> Callable[[Sequence[TWSEDataItem]], List[TWSEDataItem]]:
    """A ``ListToolSpec.prepare`` that keeps the rows with a value (not blank, not N/A) in any of ``fields``."""
    return lambda rows: [row for row in rows if has_meaningful_data(row, list(fields))]


def create_company_tool(
    mcp: FastMCP,
    spec: CompanyToolSpec,
    client: Optional[TWSEAPIClient] = None,
) -> Callable[[str], str]:
    """Register ``spec`` as a company lookup tool and return the registered function."""
    _client = client or TWSEAPIClient.get_instance()

    def tool_fn(code: StockCode) -> str:
        data = _client.fetch_company_data(spec.endpoint, code)
        if not data:
            return MSG_NO_DATA_FOR_CODE.format(
                query_target=f"公司代號 {code}", data_type=spec.empty_data_type
            )
        return format_properties_with_values_multiline(data)

    tool_fn.__name__ = spec.name
    decorated = handle_api_errors(use_code_param=True)(tool_fn)
    mcp.tool(name=spec.name, description=spec.description)(decorated)
    return decorated


def create_list_tool(
    mcp: FastMCP,
    spec: ListToolSpec,
    client: Optional[TWSEAPIClient] = None,
) -> Callable[..., str]:
    """Register ``spec`` as a list tool and return the registered function."""
    _client = client or TWSEAPIClient.get_instance()

    def _render(data, filter_value: str, limit: int, offset: int) -> str:
        if spec.prepare:
            data = spec.prepare(data)
        if not data:
            return MSG_NO_DATA.format(data_type=spec.empty_data_type)
        if spec.filter_field and filter_value:
            data = [d for d in data if filter_value in (d.get(spec.filter_field) or "")]
        return format_list_response(data, spec.label, spec.formatter, limit=limit, offset=offset)

    def with_name_filter(name: str = "", limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        return _render(_client.fetch_data(spec.endpoint), name, limit, offset)

    def without_name_filter(limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        return _render(_client.fetch_data(spec.endpoint), "", limit, offset)

    # The signature is the tool's schema: a `name` parameter only where the spec filters on a field.
    tool_fn: Callable[..., str] = with_name_filter if spec.filter_field else without_name_filter
    tool_fn.__name__ = spec.name
    tool_fn.__doc__ = spec.description
    decorated = handle_api_errors()(tool_fn)
    mcp.tool(name=spec.name)(decorated)
    return decorated
