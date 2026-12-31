"""Dividend distribution (股利分派情形) from MOPS t05st09_2, recent or any span of years.

Replaces the OpenAPI t187ap45_L tool, which only listed the latest board resolutions of
listed companies; this covers OTC/emerging/public companies and quarterly dividends too.
"""

from typing import List, Optional
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from sources.mops.dividends import Dividend, YearType, dividend_history
from utils import TWSEAPIClient
from toolkit import StockCode, Year, handle_api_errors
from utils.date_helper import taipei_today
from utils.mops import to_roc_year

MAX_YEARS = 10
YEAR_TYPE_LABELS = {"dividend": "股利所屬年度", "board": "董事會決議年度"}  # YearType


def format_dividends(dividends: List[Dividend], label: str) -> List[str]:
    """One stock class as a heading and a line per distribution."""
    if not dividends:
        return []
    return [f"〔{label}〕"] + [
        " | ".join(([d.stock] if d.stock else []) + [f"{column}:{value}" for column, value in d.values.items()])
        for d in dividends]


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    """Register MOPS dividend history tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors(use_code_param=True)
    def get_company_dividend(code: StockCode, start_year: Year = "", end_year: Year = "",
                             year_type: YearType = "dividend") -> str:
        """查詢公司股利分派（公開資訊觀測站）：預設近兩年，也可回溯多年評估配息穩定性。
        上市、上櫃、興櫃、公開發行公司皆可，季配息公司會列出每一季的股利。

        回傳：每次股利分派的決議進度、所屬年（季）度、董事會決議日、股東會日期、當期淨利、
        現金股利（盈餘/法定公積/資本公積，元/股）、股票股利（元/股）

        Args:
            code: 股票代號，例如 "2330"
            start_year: 起始年度，西元（"2021"）或民國（"110"）皆可；留空＝去年起
            end_year: 結束年度（選填，預設今年；有指定 start_year 時預設同 start_year）。區間最多 10 年
            year_type: "dividend"＝依股利所屬年度（預設，例如 2024 年盈餘所配的股利）；
                "board"＝依董事會決議年度
        """
        this_year = taipei_today().year - 1911
        if start_year:
            first = to_roc_year(start_year)
            last = to_roc_year(end_year) if end_year else first
        else:
            # 預設涵蓋最近一次決議：今年與去年（股利所屬年度常落後決議一年）
            first, last = this_year - 1, (to_roc_year(end_year) if end_year else this_year)
        if first > last:
            raise ToolError("起始年度不可晚於結束年度")
        if last - first + 1 > MAX_YEARS:
            raise ToolError(f"查詢區間最多 {MAX_YEARS} 年，請縮小範圍")

        history = dividend_history(_client, code, first, last, year_type)
        lines = [] if history is None else (format_dividends(history.common, "普通股")
                                            + format_dividends(history.preferred, "特別股"))
        if history is None or not lines:
            return f"查無 {code} 在民國 {first}～{last} 年的股利分派資料"
        header = f"【{history.name}({code}) 股利分派歷史 民國{first}～{last}年（依{YEAR_TYPE_LABELS[year_type]}）】\n"
        return header + "\n".join(lines)
