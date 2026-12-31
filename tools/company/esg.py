"""Company ESG and governance tools."""

from fastmcp import FastMCP

from toolkit import CompanyToolSpec, ListToolSpec, create_company_tool, create_list_tool, with_values
from utils import TWSEAPIClient, TWSEDataItem

# Simple company data tools
SIMPLE_ESG_TOOLS: list[CompanyToolSpec] = [
    CompanyToolSpec("/opendata/t187ap46_L_9", "get_company_governance_info",
                    "根據股票代號查詢上市公司公司治理資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_8", "get_company_climate_management",
                    "根據股票代號查詢上市公司氣候相關議題管理資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_19", "get_company_risk_management",
                    "根據股票代號查詢上市公司風險管理政策資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_13", "get_company_supply_chain_management",
                    "根據股票代號查詢上市公司供應鏈管理資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_16", "get_company_info_security",
                    "根據股票代號查詢上市公司資訊安全資料。"),
    CompanyToolSpec("/opendata/t187ap46_L_20", "get_company_anticompetitive_litigation",
                    "根據股票代號查詢上市公司反競爭行為法律訴訟損失資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_17", "get_company_inclusive_finance",
                    "根據股票代號查詢上市公司普惠金融資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_15", "get_company_community_relations",
                    "根據股票代號查詢上市公司社區關係資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_18", "get_company_ownership_and_control",
                    "根據股票代號查詢上市公司持股及控制力資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_14", "get_company_product_quality_safety",
                    "根據股票代號查詢上市公司產品品質與安全資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_12", "get_company_food_safety",
                    "根據股票代號查詢上市公司食品安全資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_11", "get_company_product_lifecycle",
                    "根據股票代號查詢上市公司產品生命週期資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_10", "get_company_fuel_management",
                    "根據股票代號查詢上市公司燃料管理資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_7", "get_company_investor_communications",
                    "根據股票代號查詢上市公司投資人溝通資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_6", "get_company_board_info",
                    "根據股票代號查詢上市公司董事會資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_5", "get_company_human_development",
                    "根據股票代號查詢上市公司人力發展資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_4", "get_company_waste_management",
                    "根據股票代號查詢上市公司廢棄物管理資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_3", "get_company_water_management",
                    "根據股票代號查詢上市公司水資源管理資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_2", "get_company_energy_management",
                    "根據股票代號查詢上市公司能源管理資訊。"),
    CompanyToolSpec("/opendata/t187ap46_L_1", "get_company_greenhouse_gas_emissions",
                    "根據股票代號查詢上市公司溫室氣體排放資訊。"),
]


_ANTICOMPETITIVE_LOSS = "因與反競爭行為條例相關的法律訴訟而造成的金錢損失總額(仟元)"
_LOANS = "對促進小型企業及社區發展的貸放件數(件)"
_LOAN_BALANCE = "對促進小型企業及社區發展的貸放餘額(仟元)"
_TRAINEES = "對缺少銀行服務之弱勢族群提供金融教育之參與人數(人)"
_REFINERIES = "在人口密集地區的煉油廠數量(座)"


def _company(i: TWSEDataItem) -> str:
    return f"- {i.get('公司名稱', 'N/A')} ({i.get('公司代號', 'N/A')})"


# Every company with a value in a column most leave at 0 or N/A.
ESG_LIST_TOOLS: list[ListToolSpec] = [
    ListToolSpec(
        endpoint="/opendata/t187ap46_L_20", name="get_companies_with_anticompetitive_losses",
        summary="查詢所有已申報反競爭行為法律訴訟損失的上市公司（排除零值及N/A）。",
        label="上市公司反競爭行為法律訴訟損失", empty_data_type="上市公司反競爭行為法律訴訟損失",
        prepare=with_values(_ANTICOMPETITIVE_LOSS),
        formatter=lambda i: f"{_company(i)}: {i.get(_ANTICOMPETITIVE_LOSS, 'N/A')} 千元 (報告年度: {i.get('報告年度', 'N/A')})\n",
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap46_L_17", name="get_companies_with_inclusive_finance_data",
        summary="查詢所有已申報普惠金融活動的上市公司（排除零值及N/A）。",
        label="上市公司普惠金融數據", empty_data_type="上市公司普惠金融",
        prepare=with_values(_LOANS, _LOAN_BALANCE, _TRAINEES),
        formatter=lambda i: (f"{_company(i)} [報告年度: {i.get('報告年度', 'N/A')}]\n"
                             f"  貸放件數: {i.get(_LOANS, 'N/A')} 件\n"
                             f"  貸放餘額: {i.get(_LOAN_BALANCE, 'N/A')} 千元\n"
                             f"  金融教育參與人數: {i.get(_TRAINEES, 'N/A')} 人\n"),
    ),
    ListToolSpec(
        endpoint="/opendata/t187ap46_L_15", name="get_companies_with_refineries_in_populated_areas",
        summary="查詢所有已申報在人口密集區設有煉油廠的上市公司（排除零值及N/A）。",
        label="在人口密集地區設有煉油廠的上市公司", empty_data_type="上市公司在人口密集地區設有煉油廠的",
        prepare=with_values(_REFINERIES),
        formatter=lambda i: f"{_company(i)}: {i.get(_REFINERIES, 'N/A')} 座 (報告年度: {i.get('報告年度', 'N/A')})\n",
    ),
]


def register_tools(mcp: FastMCP, client: TWSEAPIClient | None = None) -> None:
    """Register company ESG tools with the MCP instance."""
    for spec in SIMPLE_ESG_TOOLS:
        create_company_tool(mcp, spec, client)
    for spec in ESG_LIST_TOOLS:
        create_list_tool(mcp, spec, client)
