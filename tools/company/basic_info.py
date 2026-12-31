"""Company basic information tools."""

from collections.abc import Sequence

from fastmcp import FastMCP

from toolkit import (
    CompanyToolSpec,
    Limit,
    ListToolSpec,
    Offset,
    StockCode,
    create_company_tool,
    create_list_tool,
    handle_api_errors,
    with_values,
)
from utils import (
    DEFAULT_DISPLAY_LIMIT,
    MSG_NO_DATA,
    TWSEAPIClient,
    TWSEDataItem,
    format_list_response,
    format_meaningful_fields_only,
    is_empty_or_na,
    truncate,
)


def _fmt_ownership_change(i):
    result = f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): {i.get('經營權異動日期', 'N/A')}\n"
    desc = i.get("經營權異動說明", "")
    if desc:
        result += f"  說明: {truncate(desc)}\n"
    return result


def _fmt_cumulative_voting(i):
    result = f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): {i.get('董監事選任方式', 'N/A')}"
    meeting_date = i.get("股東常(臨時)會日期-日期", "")
    if meeting_date:
        result += f" (股東會日期: {meeting_date})"
    return result + "\n"


def _fmt_proposal_exercise(i):
    result = f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): 股東會 {i.get('召開股東會日期', 'N/A')}\n"
    period = i.get("股東依公司法第172條之1行使提案權-提案受理期間", "")
    if period:
        result += f"  提案受理期間: {period}\n"
    content = i.get("提案內容", "")
    if content:
        result += f"  提案內容: {truncate(content)}\n"
    return result


def _fmt_insufficient_shares(i):
    shortages = [f"{who}不足 {i[field]} 股" for who, field in (("董事", "全體董事不足股數"), ("監察人", "全體監察人不足股數"))
                 if not is_empty_or_na(i.get(field))]
    return f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): {', '.join(shortages)}\n"


def _companies(rows: Sequence[TWSEDataItem]) -> list[TWSEDataItem]:
    """One row per company, by code, of a feed with one row per director."""
    return sorted({r["公司代號"]: r for r in rows if r.get("公司代號")}.values(), key=lambda r: r["公司代號"])


def _fmt_meeting_announcement(i):
    details = format_meaningful_fields_only(i, ["公司代號", "公司名稱", "出表日期"])
    lines = [f"【{i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')})】"]
    lines += [f"   {line}" for line in details.split("\n") if line.strip()]
    return "\n".join(lines) + "\n\n"


def _fmt_meeting_date(i):
    return (f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): {i.get('股東常(臨時)會', 'N/A')} - "
            f"{i.get('開會日期', 'N/A')} at {i.get('開會地點', 'N/A')}, 電子投票: {i.get('是否採電子投票', 'N/A')}\n")


def _fmt_business_scope_change(i):
    result = f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): {i.get('年度', 'N/A')}Q{i.get('季別', 'N/A')}\n"
    desc = i.get("營業範圍重大變更說明", "")
    if desc:
        result += f"  變更說明: {truncate(desc)}\n"
    return result


_COMPANY_NAME_HINT = "公司名稱關鍵字（選填）"
_MEETING_FIELDS = ("公司代號", "公司名稱", "股東常(臨時)會日期-日期", "股東常(臨時)會日期-常或臨時")
_INSUFFICIENT_MONTHS = ("連續不足達3個月", "連續不足達4個月", "連續不足達5個月", "連續不足達6個月", "連續不足達7個月",
                        "連續不足達8個月", "連續不足達9個月", "連續不足達10個月", "連續不足達11個月", "連續不足達12個月",
                        "連續不足逾1年以上")

# Simple list tools: fetch → optional name filter → paginate.
SIMPLE_LIST_TOOLS: list[ListToolSpec] = [
    ListToolSpec(
        endpoint="/announcement/punish", name="get_market_disposal_stocks",
        summary="查詢集中市場公布處置股票。",
        label="集中市場公布處置股票", empty_data_type="集中市場公布處置股票",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        formatter=lambda i: f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): {i.get('DispositionMeasures', 'N/A')} - {i.get('ReasonsOfDisposition', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap24_L", name="get_companies_with_ownership_changes",
        summary="查詢上市公司經營權及營業範圍異(變)動專區-經營權異動公司。",
        label="上市公司經營權異動資料", empty_data_type="上市公司經營權異動",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        formatter=_fmt_ownership_change,
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap26_L", name="get_companies_ownership_changes_business_scope",
        summary="查詢上市公司經營權及營業範圍異(變)動專區-經營權異動且營業範圍重大變更停止買賣公司。",
        label="經營權異動且營業範圍重大變更停止買賣公司資料",
        empty_data_type="經營權異動且營業範圍重大變更停止買賣公司",
        formatter=lambda i: f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): {i.get('停止買賣開始日', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap27_L", name="get_companies_ownership_changes_business_scope_trading",
        summary="查詢上市公司經營權及營業範圍異(變)動專區-經營權異動且營業範圍重大變更列為變更交易公司。",
        label="經營權異動且營業範圍重大變更列為變更交易公司資料",
        empty_data_type="經營權異動且營業範圍重大變更列為變更交易公司",
        formatter=lambda i: f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): {i.get('變更交易開始日', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap33_L", name="get_company_ceo_dual_role",
        summary="查詢上市公司董事長是否兼任總經理。",
        label="上市公司董事長兼任總經理資料", empty_data_type="上市公司董事長兼任總經理",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        formatter=lambda i: f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): {i.get('董事長是否兼任總經理', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap34_L", name="get_companies_cumulative_voting",
        summary="查詢上市公司採累積投票制、全額連記法、候選人提名制選任董監事及當選資料彙總表。",
        label="上市公司採累積投票制選任董監事資料", empty_data_type="上市公司採累積投票制選任董監事",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        formatter=_fmt_cumulative_voting,
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap35_L", name="get_company_shareholder_proposal_exercise",
        summary="查詢上市公司股東行使提案權情形彙總表。",
        label="上市公司股東行使提案權資料", empty_data_type="上市公司股東行使提案權",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        formatter=_fmt_proposal_exercise,
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap08_L", name="get_company_board_insufficient_shares",
        summary="查詢上市公司董事、監察人持股不足法定成數彙總表。",
        label="董監事持股不足法定成數資料", empty_data_type="董監事持股不足法定成數",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        prepare=with_values("全體董事不足股數", "全體監察人不足股數"),
        formatter=_fmt_insufficient_shares,
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap30_L", name="get_companies_with_independent_directors",
        summary="查詢上市公司獨立董監事兼任情形彙總表。",
        label="具有獨立董監事資料的上市公司", empty_data_type="上市公司獨立董監事兼任情形",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        prepare=_companies,
        formatter=lambda i: f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')})\n",
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap38_L", name="get_company_shareholder_meeting_announcements",
        summary="查詢上市公司股東會公告-召集股東常(臨時)會公告資料彙總表(95年度起適用)。",
        label="上市公司股東會公告資料", empty_data_type="上市公司股東會公告",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        prepare=with_values(*_MEETING_FIELDS),
        formatter=_fmt_meeting_announcement,
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap41_L", name="get_company_shareholder_meeting_dates",
        summary="查詢上市公司召開股東常(臨時)會日期、地點及採用電子投票情形等資料彙總表。",
        label="上市公司股東會日期地點電子投票資料", empty_data_type="上市公司股東會日期地點電子投票",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        prepare=with_values("公司代號", "公司名稱", "開會日期", "開會地點", "是否採電子投票"),
        formatter=_fmt_meeting_date,
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap25_L", name="get_companies_with_business_scope_changes",
        summary="查詢上市公司經營權及營業範圍異(變)動專區-營業範圍重大變更公司。",
        label="上市公司營業範圍重大變更資料", empty_data_type="上市公司營業範圍重大變更",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        prepare=with_values("公司代號", "公司名稱"),
        formatter=_fmt_business_scope_change,
    ),
]

# Simple tools: every field of every row fetch_company_data(endpoint, code) finds.
SIMPLE_BASIC_INFO_TOOLS: list[CompanyToolSpec] = [
    CompanyToolSpec("/opendata/t187ap03_L", "get_company_profile",
                    "根據股票代號查詢上市公司基本資料（公司資料）：產業別、董事長、總經理、成立與上市日期、實收資本額、地址、網址等。"),
    CompanyToolSpec("/opendata/t187ap02_L", "get_company_major_shareholders",
                    "根據股票代號查詢上市公司持股逾10%大股東名單。"),
    CompanyToolSpec("/opendata/t187ap14_L", "get_company_eps_statistics",
                    "根據股票代號查詢上市公司各產業EPS統計資訊。"),
    CompanyToolSpec("/opendata/t187ap12_L", "get_company_daily_insider_trades_preannounced",
                    "根據股票代號查詢上市公司每日內部人持股轉讓事前申報表-持股轉讓日報表。"),
    CompanyToolSpec("/opendata/t187ap13_L", "get_company_daily_insider_trades_untransferred",
                    "根據股票代號查詢上市公司每日內部人持股轉讓事前申報表-持股未轉讓日報表。"),
    CompanyToolSpec("/opendata/t187ap22_L", "get_company_sec_regulatory_penalties",
                    "根據股票代號查詢上市公司金管會證券期貨局裁罰案件專區。"),
    CompanyToolSpec("/opendata/t187ap29_A_L", "get_company_director_compensation",
                    "根據股票代號查詢上市公司董事酬金相關資訊。"),
    CompanyToolSpec("/opendata/t187ap29_B_L", "get_company_supervisor_compensation",
                    "根據股票代號查詢上市公司監察人酬金相關資訊。"),
    CompanyToolSpec("/opendata/t187ap29_C_L", "get_company_consolidated_director_compensation",
                    "根據股票代號查詢上市公司合併報表董事酬金相關資訊。"),
    CompanyToolSpec("/opendata/t187ap29_D_L", "get_company_consolidated_supervisor_compensation",
                    "根據股票代號查詢上市公司合併報表監察人酬金相關資訊。"),
    CompanyToolSpec("/opendata/t187ap23_L", "get_company_information_disclosure_violations",
                    "根據股票代號查詢上市公司違反資訊申報、重大訊息及說明記者會規定專區。"),
    CompanyToolSpec("/opendata/t187ap03_P", "get_public_company_profile",
                    "根據股票代號查詢公開發行公司基本資料。"),
    CompanyToolSpec("/opendata/t187ap32_L", "get_company_governance_regulations",
                    "根據股票代號查詢上市公司公司治理之相關規程規則。"),
]


def register_tools(mcp: FastMCP, client: TWSEAPIClient | None = None) -> None:
    """Register company basic info tools with the MCP instance."""

    _client = client or TWSEAPIClient.get_instance()

    for spec in SIMPLE_BASIC_INFO_TOOLS:
        create_company_tool(mcp, spec, client)

    for spec in SIMPLE_LIST_TOOLS:
        create_list_tool(mcp, spec, client)

    # --- Complex tools with custom logic ---

    @mcp.tool
    @handle_api_errors()
    def get_companies_with_csr_reports_103(limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢民國103年應編製及申報企業社會責任報告書之公司。

        Args:
            limit: 回傳筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        # TWSE 已下架這份 2015 年的靜態資料集：端點回 302 導向自家 /404.html。
        # 這裡是唯一保留在地捕捉的地方——來源確定不存在，而非暫時故障，
        # 回一句「查詢失敗」對使用者沒有幫助，不如直接指路。其餘端點一律讓
        # 例外往上傳，避免故障被偽裝成查無資料。
        unavailable = (
            "查無 103 年度 CSR 報告名單：來源端點已由 TWSE 下架（轉址至 404）。\n"
            "建議改查近年永續報告（ESG）相關端點，或至公司官網/公告查詢。"
        )
        try:
            data = _client.fetch_data("/static/20151104/CSR103")
        except ValueError:
            return unavailable
        if not data:
            return unavailable

        valid = with_values("公司代號", "公司名稱")(data)
        if not valid:
            return "查無有效的公司名單（欄位皆為空或 N/A）。\n請稍後再試或改查其他相關來源。"
        return format_list_response(valid, "103年度需編製CSR報告書公司",
                                    lambda i: f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')})\n",
                                    limit=limit, offset=offset)

    @mcp.tool
    @handle_api_errors()
    def get_company_board_insufficient_shares_consecutive() -> str:
        """查詢上市公司董事、監察人持股不足法定成數連續達3個月以上彙總表。"""
        rows = _client.fetch_data("/opendata/t187ap10_L")
        listed = [f"{months}: {row[months]}" for row in rows for months in _INSUFFICIENT_MONTHS if (row.get(months) or "").strip()]
        if not listed:
            return MSG_NO_DATA.format(data_type="董監事持股不足法定成數連續達 3 個月以上的公司")
        return "董監事持股不足法定成數連續達 3 個月以上的公司：\n\n" + "\n".join(listed)

    @mcp.tool
    @handle_api_errors()
    def get_company_shareholder_meeting_announcements_by_code(code: StockCode) -> str:
        """根據股票代號查詢上市公司股東會公告-召集股東常(臨時)會公告資料彙總表。"""
        meetings = _client.fetch_company_data("/opendata/t187ap38_L", code)
        if not meetings:
            return f"查無股票代碼 {code} 的股東會公告資料。"

        # A company calling both a regular and an extraordinary meeting has a row for each.
        details = [format_meaningful_fields_only(m, ["公司代號", "公司名稱", "出表日期"]) or "無其他詳細資訊。" for m in meetings]
        count = f"（共 {len(meetings)} 場）" if len(meetings) > 1 else ""
        return f"{meetings[0].get('公司名稱', 'N/A')} ({code}) 股東會公告資訊{count}：\n\n" + f"\n{'-' * 30}\n".join(details)

    @mcp.tool
    @handle_api_errors()
    def get_company_board_pledged_shares() -> str:
        """查詢上市公司董事、監察人質權設定占董事及監察人實際持有股數彙總表。"""
        ranges = [f"質權比例 {row.get('百分比', 'N/A')}%：\n{row['公司名稱']}"
                  for row in _client.fetch_data("/opendata/t187ap09_L") if row.get("公司名稱")]
        if not ranges:
            return MSG_NO_DATA.format(data_type="董監事質權設定占實際持有股數")
        return "董監事質權設定占實際持有股數資料：\n\n" + "\n\n".join(ranges)
