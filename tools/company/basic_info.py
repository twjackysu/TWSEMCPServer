"""Company basic information tools."""

from collections.abc import Sequence

from fastmcp import FastMCP

from toolkit import (
    CompanyToolSpec,
    ListToolSpec,
    StockCode,
    create_company_tool,
    create_list_tool,
    dated,
    handle_api_errors,
    with_values,
)
from utils import (
    MSG_NO_DATA,
    TWSEAPIClient,
    TWSEDataItem,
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


_ELECTED = {"是": "當選", "否": "未當選", "": "（尚無選舉結果）"}


def _elections(rows: Sequence[TWSEDataItem]) -> list[TWSEDataItem]:
    """One row per meeting that elects directors, its candidates by class and result under ``候選人``, of a feed with one row
    per candidate (and one for each meeting without an election)."""
    meetings: dict[tuple, TWSEDataItem] = {}
    for r in rows:
        if r.get("是否選任董監事") == "否" or not r.get("公司代號"):
            continue
        key = tuple(r.get(field) for field in ("公司代號", "股東常(臨時)會日期-日期", "股東常(臨時)會日期-常或臨時"))
        candidates = meetings.setdefault(key, {**r, "候選人": {}})["候選人"]
        if r.get("候選人姓名"):
            elected = r.get("是否當選") or ""
            result = f"{r.get('候選人類別', 'N/A')}{_ELECTED.get(elected, f'（是否當選：{elected}）')}"
            candidates.setdefault(result, []).append(" ".join(r["候選人姓名"].split()))
    return list(meetings.values())


def _fmt_election(i):
    nominated = "，採候選人提名制" if i.get("是否採候選人提名制選任董監事") == "是" else ""
    lines = [f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): 股東{i.get('股東常(臨時)會日期-常或臨時', '會')} "
             f"{i.get('股東常(臨時)會日期-日期', 'N/A')}（{i.get('董監事選任方式', 'N/A')}{nominated}）"]
    lines += [f"  {result}: {'、'.join(names)}" for result, names in i["候選人"].items()]
    return "\n".join(lines) + "\n"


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
    return f"- {i.get('公司名稱', 'N/A').strip()} ({i.get('公司代號', 'N/A')}): {', '.join(shortages)}\n"


def _independent_directors(rows: Sequence[TWSEDataItem]) -> list[TWSEDataItem]:
    """One row per independent director, by company, with the number of posts held elsewhere under ``兼任職數``, of a feed with
    one row per post and other directors too.

    The posts are counted, not named: from a director's second post on, the feed publishes the election date in place of
    the other company's name (4,393 of 8,394 rows on 2026-12-31). 主要現職 names them.
    """
    directors: dict[tuple, TWSEDataItem] = {}
    for r in rows:
        if not r.get("公司代號") or "獨立" not in r.get("職稱", ""):
            continue
        director = directors.setdefault((r["公司代號"], r.get("姓名")), {**r, "兼任職數": 0})
        director["兼任職數"] += bool((r.get("其他公司職稱") or r.get("目前兼任其他公司名稱") or "").strip())
    return sorted(directors.values(), key=lambda r: r["公司代號"])


def _fmt_independent_director(i):
    posts = f"，兼任其他公司 {i['兼任職數']} 職" if i["兼任職數"] else ""
    now = "、".join(" ".join(line.split()) for line in (i.get("主要現職") or "").splitlines() if line.strip())
    return (f"- {i.get('公司名稱', 'N/A')} ({i['公司代號']}) {i['職稱']} {i.get('姓名', 'N/A')}（就任 {i.get('就任日期', 'N/A')}{posts}）"
            f"{f': 主要現職 {now}' if now else ''}\n")


def _fmt_disposal(i):
    return (f"- {i.get('Name', 'N/A')} ({i.get('Code', 'N/A')}): 處置期間 {i.get('DispositionPeriod', 'N/A')} | "
            f"{i.get('DispositionMeasures', 'N/A')} | 原因 {i.get('ReasonsOfDisposition', 'N/A')} | 公布日期 {i.get('Date', 'N/A')}\n")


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
        summary="查詢集中市場公布處置股票：處置期間、第幾次處置與原因。",
        label="集中市場公布處置股票", empty_data_type="集中市場公布處置股票",
        filter_field="Name", name_hint="股票名稱關鍵字（選填）",
        prepare=with_values("Code"),
        formatter=_fmt_disposal,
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
        prepare=with_values("公司代號"),  # with no such company the feed holds one blank row
        formatter=lambda i: f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): 停止買賣開始日 {i.get('停止買賣開始日', 'N/A')}\n",
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap27_L", name="get_companies_ownership_changes_business_scope_trading",
        summary="查詢上市公司經營權及營業範圍異(變)動專區-經營權異動且營業範圍重大變更列為變更交易公司。",
        label="經營權異動且營業範圍重大變更列為變更交易公司資料",
        empty_data_type="經營權異動且營業範圍重大變更列為變更交易公司",
        prepare=with_values("公司代號"),
        formatter=lambda i: f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')}): 變更交易開始日 {i.get('變更交易開始日', 'N/A')}\n",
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
        summary="查詢上市公司採累積投票制、全額連記法、候選人提名制選任董監事及當選資料彙總表："
                "每場改選董監事的股東會，其董事與獨立董事候選人及是否當選。",
        label="上市公司選任董監事的股東會資料", empty_data_type="上市公司選任董監事的股東會",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        prepare=_elections,
        formatter=_fmt_election,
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
        summary="查詢上市公司獨立董監事兼任情形彙總表：每位獨立董事的就任日期、兼任其他公司的職數與主要現職。",
        label="上市公司獨立董事資料", empty_data_type="上市公司獨立董監事兼任情形",
        filter_field="公司名稱", name_hint=_COMPANY_NAME_HINT,
        prepare=_independent_directors,
        formatter=_fmt_independent_director,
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
    CompanyToolSpec("/opendata/t187ap29_C_L", "get_company_consolidated_director_compensation",
                    "根據股票代號查詢上市公司合併報表董事酬金相關資訊。"),
    CompanyToolSpec("/opendata/t187ap23_L", "get_company_information_disclosure_violations",
                    "根據股票代號查詢上市公司違反資訊申報、重大訊息及說明記者會規定專區。"),
    CompanyToolSpec("/opendata/t187ap03_P", "get_public_company_profile",
                    "根據股票代號查詢公開發行公司基本資料。"),
    CompanyToolSpec("/opendata/t187ap32_L", "get_company_governance_regulations",
                    "根據股票代號查詢上市公司公司治理之相關規程規則。"),
]


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    """Register company basic info tools with the MCP instance."""

    for spec in SIMPLE_BASIC_INFO_TOOLS:
        create_company_tool(mcp, spec, client)

    for spec in SIMPLE_LIST_TOOLS:
        create_list_tool(mcp, spec, client)

    # --- Complex tools with custom logic ---

    @mcp.tool
    @handle_api_errors()
    def get_company_board_insufficient_shares_consecutive() -> str:
        """查詢上市公司董事、監察人持股不足法定成數連續達3個月以上彙總表。"""
        rows = client.fetch_data("/opendata/t187ap10_L")
        listed = [f"{months}: {row[months]}" for row in rows for months in _INSUFFICIENT_MONTHS if (row.get(months) or "").strip()]
        if not listed:
            return MSG_NO_DATA.format(data_type="董監事持股不足法定成數連續達 3 個月以上的公司")
        return dated("董監事持股不足法定成數連續達 3 個月以上的公司", rows) + "：\n\n" + "\n".join(listed)

    @mcp.tool
    @handle_api_errors()
    def get_company_shareholder_meeting_announcements_by_code(code: StockCode) -> str:
        """根據股票代號查詢上市公司股東會公告-召集股東常(臨時)會公告資料彙總表。"""
        meetings = client.fetch_company_data("/opendata/t187ap38_L", code)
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
        rows = client.fetch_data("/opendata/t187ap09_L")
        # 百分比 is published as "90 以上"
        ranges = [f"質權比例 {'% '.join(row.get('百分比', 'N/A').split())}：\n{row['公司名稱']}" for row in rows if row.get("公司名稱")]
        if not ranges:
            return MSG_NO_DATA.format(data_type="董監事質權設定占實際持有股數")
        return dated("董監事質權設定占實際持有股數資料", rows) + "：\n\n" + "\n\n".join(ranges)
