"""Company financial report tools from the TWSE OpenAPI (forecast achievement, profitability
analysis, etc.). The statements themselves (損益表/資產負債表/現金流量表) live in
tools/mops/financial_statements.py."""

from typing import Annotated, List, Literal, Optional
from fastmcp import FastMCP
from pydantic import Field
from utils import TWSEAPIClient, TWSEDataItem, format_titled_list
from utils.parse import float_or_none
from toolkit import CompanyToolSpec, Offset, create_company_tool, handle_api_errors

# One summary row is two lines; more than this per reply is past what a model can use.
MAX_PROFITABILITY_ROWS = 100

# order_by names shown to callers → t187ap17_L column names. The full column names are
# accepted too: the previous default was one, so earlier callers may still send it.
PROFITABILITY_SORT_FIELDS = {
    "公司代號": "公司代號",
    "公司名稱": "公司名稱",
    "年度": "年度",
    "季別": "季別",
    "營業收入(百萬元)": "營業收入(百萬元)",
    "毛利率(%)": "毛利率(%)(營業毛利)/(營業收入)",
    "營業利益率(%)": "營業利益率(%)(營業利益)/(營業收入)",
    "稅前純益率(%)": "稅前純益率(%)(稅前純益)/(營業收入)",
    "稅後純益率(%)": "稅後純益率(%)(稅後純益)/(營業收入)",
}
TEXT_SORT_FIELDS = {"公司代號", "公司名稱"}
# order_by: a short name (a key above) or, as before #106 fixed the docstring, the column name itself.
ProfitabilitySort = Literal[
    "公司代號", "公司名稱", "年度", "季別", "營業收入(百萬元)", "毛利率(%)", "營業利益率(%)", "稅前純益率(%)", "稅後純益率(%)",
    "毛利率(%)(營業毛利)/(營業收入)", "營業利益率(%)(營業利益)/(營業收入)", "稅前純益率(%)(稅前純益)/(營業收入)",
    "稅後純益率(%)(稅後純益)/(營業收入)",
]


def profitability_sort_field(order_by: str) -> str:
    """The t187ap17_L column for ``order_by`` (a ``ProfitabilitySort`` value; the schema rejects others)."""
    return PROFITABILITY_SORT_FIELDS.get(order_by, order_by)


def sort_companies(rows: List[TWSEDataItem], field: str, descending: bool) -> List[TWSEDataItem]:
    """``rows`` by ``field``. A company without a figure there (about five publish no margin) goes last either way."""
    if field in TEXT_SORT_FIELDS:
        return sorted(rows, key=lambda r: str(r.get(field, "")), reverse=descending)
    values = [(float_or_none(r.get(field)), r) for r in rows]
    known = sorted(((v, r) for v, r in values if v is not None), key=lambda pair: pair[0], reverse=descending)
    return [r for _, r in known] + [r for v, r in values if v is None]


# Simple tools: fetch_company_data(endpoint, code) → format as properties.
SIMPLE_FINANCIAL_TOOLS: List[CompanyToolSpec] = [
    CompanyToolSpec("/opendata/t187ap15_L", "get_company_quarterly_earnings_forecast_achievement",
                    "根據股票代號查詢上市公司截至各季綜合損益財測達成情形(簡式)。"),
    CompanyToolSpec("/opendata/t187ap16_L", "get_company_quarterly_audit_variance",
                    "根據股票代號查詢上市公司當季綜合損益經會計師查核(核閱)數與當季預測數差異達百分之十以上者(簡式)。"),
    CompanyToolSpec("/opendata/t187ap17_L", "get_company_profitability_analysis",
                    "根據股票代號查詢上市公司營益分析。"),
    CompanyToolSpec("/opendata/t187ap31_L", "get_company_financial_reports_supervisor_acknowledgment",
                    "根據股票代號查詢上市公司財務報告經監察人承認情形。"),
]


def format_profitability(row: TWSEDataItem) -> str:
    def value(field: str) -> str:
        return row.get(field, "N/A")

    return (
        f"- {value('公司代號')} {value('公司名稱')} ({value('年度')}年Q{value('季別')}):\n"
        f"  營收: {value('營業收入(百萬元)')}百萬, 毛利率: {value('毛利率(%)(營業毛利)/(營業收入)')}%, "
        f"營益率: {value('營業利益率(%)(營業利益)/(營業收入)')}%, 稅後淨利率: {value('稅後純益率(%)(稅後純益)/(營業收入)')}%"
    )


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register company financials tools with the MCP instance."""

    _client = client or TWSEAPIClient.get_instance()

    for spec in SIMPLE_FINANCIAL_TOOLS:
        create_company_tool(mcp, spec, client)

    # --- Tool with custom sorting/pagination ---

    @mcp.tool
    @handle_api_errors()
    def get_company_profitability_analysis_summary(
        order_by: ProfitabilitySort = "稅後純益率(%)",
        order_direction: Literal["asc", "desc"] = "desc",
        limit: Annotated[int, Field(ge=1, le=MAX_PROFITABILITY_ROWS)] = 20,
        offset: Offset = 0,
    ) -> str:
        """查詢上市公司營益分析查詢彙總表(全體公司彙總報表)。

        Args:
            order_by: 排序欄位（預設 稅後純益率(%)）。可用欄位：公司代號、公司名稱、營業收入(百萬元)、毛利率(%)、營業利益率(%)、稅前純益率(%)、稅後純益率(%)、年度、季別
            order_direction: 排序方向，'asc' 為遞增，'desc' 為遞減（預設 'desc'）
            limit: 回傳筆數上限（預設 20，最多 100）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        sort_field = profitability_sort_field(order_by)
        data = _client.fetch_data("/opendata/t187ap17_L")
        if not data:
            return "目前沒有營益分析查詢彙總表資料。"

        arrow = "↑" if order_direction == "asc" else "↓"
        return format_titled_list(
            sort_companies(data, sort_field, descending=order_direction == "desc"), "上市公司營益分析", format_profitability,
            limit, offset, data_type="營益分析資料", note=f"依 {sort_field} {arrow} 排序")
