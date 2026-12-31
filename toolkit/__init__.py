"""Building blocks for tool modules: the MCP side of the server.

``utils/`` holds the data side (HTTP client, parsing, formatting) and never imports fastmcp;
everything that knows about MCP tools — the error boundary and the tool specs/factories — is here.
"""

from .decorators import handle_api_errors
from .factory import CompanyToolSpec, ListToolSpec, create_company_tool, create_list_tool, dated, with_values
from .params import (
    Limit,
    Month,
    Offset,
    RequiredTradingDate,
    RequiredYear,
    StockCode,
    TradingDate,
    Year,
    YearMonth,
)
from .response_limit import response_limit
from .stocks import format_stock_list, select_stocks
from .structured import output_schema, structured_reply
from .validation import ArgumentErrorsInChinese

__all__ = [
    "handle_api_errors",
    "Limit",
    "Offset",
    "TradingDate",
    "RequiredTradingDate",
    "Year",
    "RequiredYear",
    "Month",
    "YearMonth",
    "StockCode",
    "ArgumentErrorsInChinese",
    "response_limit",
    "select_stocks",
    "format_stock_list",
    "output_schema",
    "structured_reply",
    "CompanyToolSpec",
    "ListToolSpec",
    "create_company_tool",
    "create_list_tool",
    "dated",
    "with_values",
]
