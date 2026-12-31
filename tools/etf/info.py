"""ETF basic information, for every issuer and both markets.

Three sources, each covering a different part:
- SITCA ETF zone (``sources.sitca.etf_zone``): 經理公司, 成立日, 分類, 追蹤指數, 配息 for ~340
  domestic ETFs of every issuer, TWSE- and TPEx-listed alike.
- TWSE openapi t187ap47_L 基金基本資料彙總表: TWSE-listed funds only, but with 經理人, 保管機構,
  上市日期, 發行單位數 and also the futures-trust / foreign-currency codes SITCA lacks.
- TPEx website ETF/list + ETF/detail: TPEx-listed ETFs, with 管理費 / 保管費 and trading rules.

This replaces get_fund_basic_info (t187ap47_L only): on 2026-10-14 every t187ap47_L code is
listed here and a single-code lookup shows all of its fields.
"""

import html
import re
from dataclasses import dataclass
from typing import Any

from fastmcp import FastMCP

from sources.sitca.etf_zone import EtfInfo, etf_infos
from sources.tpex.etf import ETF_TYPES, EtfType, tpex_etf_detail, tpex_etfs
from toolkit import Limit, Offset, StockCode, handle_api_errors
from utils import DEFAULT_DISPLAY_LIMIT, TWSEAPIClient, format_list_response
from utils.deadline import time_budget

# Time for one call's requests (utils/deadline.py): two SITCA pages, t187ap47_L and up to four TPEx ones for one code.
INFO_BUDGET = 90
FUND_BASIC_ENDPOINT = "/opendata/t187ap47_L"


@dataclass(frozen=True)
class ListedEtf:
    """One line of the ETF list, from either SITCA or t187ap47_L."""
    code: str
    short_name: str
    issuer: str       # "" for the funds only t187ap47_L has
    category: str
    index: str
    inception: str
    fund_name: str

    def matches(self, issuer: str, category: str, keyword: str) -> bool:
        text = " ".join((self.code, self.short_name, self.fund_name, self.index))
        return ((not issuer or issuer in self.issuer or issuer in self.fund_name)
                and category in self.category
                and keyword.lower() in text.lower())


def _fmt_ymd(text: str) -> str:
    """20030625 (SITCA) or 0920630 (ROC, t187ap47_L) → 2003-06-25; anything else unchanged."""
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    if re.fullmatch(r"\d{7}", text):
        return f"{int(text[:3]) + 1911}-{text[3:5]}-{text[5:]}"
    return text


def from_sitca(etf: EtfInfo) -> ListedEtf:
    return ListedEtf(code=etf.code, short_name=etf.short_name, issuer=etf.issuer, category=etf.category,
                     index=etf.index, inception=_fmt_ymd(etf.inception), fund_name=etf.fund_name)


def from_twse(fund: dict[str, Any]) -> ListedEtf:
    """A row of t187ap47_L, whose names carry HTML entities ("S&amp;P")."""
    def text(field: str) -> str:
        return html.unescape(str(fund.get(field, ""))).strip()

    return ListedEtf(code=text("基金代號"), short_name=text("基金簡稱"), issuer="", category=text("基金類型"),
                     index=text("標的指數/追蹤指數名稱"), inception=_fmt_ymd(text("成立日期")), fund_name=text("基金中文名稱"))


def format_listed(etf: ListedEtf) -> str:
    details = [d for d in (etf.issuer, etf.category, etf.index, etf.inception) if d]
    return " | ".join([f"- {etf.code} {etf.short_name}", *details]) + "\n"


def sitca_section(etf: EtfInfo | None) -> list[str]:
    if etf is None:
        return []
    items = (("經理公司", etf.issuer), ("基金名稱", etf.fund_name), ("基金成立日期", _fmt_ymd(etf.inception)),
             ("分類", etf.category), ("追蹤指數", etf.index), ("配息", etf.distribution))
    return ["\n▍投信投顧公會"] + [f"{label}: {value}" for label, value in items if value and value != "-"]


def twse_section(fund: dict[str, Any] | None) -> list[str]:
    if fund is None:
        return []
    lines = ["\n▍證交所基金基本資料"]
    for field, cell in fund.items():
        value = html.unescape(str(cell)).strip()
        if value and field not in ("出表日期", "基金代號"):
            # Only the date fields: 發行單位數 and 基金統一編號 can be eight digits long too.
            lines.append(f"{field}: {_fmt_ymd(value) if field.endswith('日期') else value}")
    return lines


def tpex_section(client: TWSEAPIClient, code: str) -> list[str]:
    etf_type: EtfType | None = next(
        (t for t in ETF_TYPES if any(e.code == code for e in tpex_etfs(client, t))), None)
    if etf_type is None:
        return []
    items = [f"{name}: {value}" for section in tpex_etf_detail(client, etf_type, code)
             for name, value in section.items if value and name != "證券代號"]
    return ["\n▍櫃買中心商品規格", *items] if items else []


def describe_etf(client: TWSEAPIClient, code: str) -> str:
    """Everything the three sources have on one ETF, a section each."""
    sitca = next((etf for etf in etf_infos(client) if etf.code == code), None)
    twse = next((f for f in client.fetch_data(FUND_BASIC_ENDPOINT) if str(f.get("基金代號", "")).strip() == code), None)
    sections = sitca_section(sitca) + twse_section(twse) + tpex_section(client, code)
    if not sections:
        return f"查無 ETF 代號 {code} 的基本資料（請確認代號，例如 0050、00679B）"
    name = (sitca.short_name if sitca else "") or (from_twse(twse).short_name if twse else "") or code
    return "\n".join([f"【{code} {name} ETF 基本資料】", *sections])


def listed_etfs(client: TWSEAPIClient) -> list[ListedEtf]:
    """Every ETF by code. Futures-trust and foreign-currency codes are not SITCA funds; t187ap47_L still has them."""
    etfs = {etf.code: from_sitca(etf) for etf in etf_infos(client)}
    for fund in map(from_twse, client.fetch_data(FUND_BASIC_ENDPOINT)):
        if fund.code:
            etfs.setdefault(fund.code, fund)
    return [etfs[code] for code in sorted(etfs)]


def register_tools(mcp: FastMCP, client: TWSEAPIClient | None = None) -> None:
    """Register ETF basic-info tools."""
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    @time_budget(INFO_BUDGET, "已查到的頁面會快取，稍後再試會較快")
    def get_etf_info(code: StockCode = "", issuer: str = "", category: str = "", keyword: str = "",
                     limit: Limit = DEFAULT_DISPLAY_LIMIT, offset: Offset = 0) -> str:
        """查詢 ETF 基本資料，涵蓋所有投信、上市與上櫃（含債券 ETF、主動式 ETF）。
        指定 code 時列出單一 ETF 的完整資料：經理公司、成立／上市日、分類、追蹤指數、配息頻率、
        經理人、保管機構；上櫃 ETF 另有管理費、保管費與交易規則。
        不指定 code 時列出 ETF 清單，可用 issuer／category／keyword 篩選。

        回傳：單一 ETF：各來源的基本資料；清單：代號、簡稱、經理公司、分類、追蹤指數、成立日

        Args:
            code: ETF 證券代號，例如 "0050"、"00679B"、"00981A"（選填，留空＝列清單）
            issuer: 投信名稱關鍵字，例如 "元大"、"國泰"（列清單時篩選）
            category: 分類關鍵字，例如 "債券"、"國外"、"槓桿"、"反向"、"上櫃"（列清單時篩選）
            keyword: 代號、名稱或追蹤指數關鍵字，例如 "高股息"、"S&P"（列清單時篩選）
            limit: 清單筆數上限（預設 50）
            offset: 跳過前 N 筆（預設 0，搭配 limit 分頁）
        """
        if code:
            return describe_etf(_client, code)
        etfs = [etf for etf in listed_etfs(_client) if etf.matches(issuer, category, keyword)]
        return format_list_response(etfs, "ETF", format_listed, limit, offset)
