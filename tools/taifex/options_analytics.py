"""TAIFEX options analytics: delta values and open interest change."""

from typing import Optional
from fastmcp import FastMCP
from utils import TWSEAPIClient, plain
from toolkit import handle_api_errors
from sources.taifex.openapi import index_options_oi_change, option_deltas
from utils.taifex import CallPut, is_side


def register_tools(mcp: FastMCP, client: Optional[TWSEAPIClient] = None) -> None:
    _client = client or TWSEAPIClient.get_instance()

    @mcp.tool
    @handle_api_errors()
    def get_options_delta(
        contract: str = "TXO",
        contract_month: str = "",
        call_put: CallPut = "",
    ) -> str:
        """查詢選擇權每日 Delta 值，可用於了解各履約價的風險敏感度與隱含方向性。
        Delta 接近 1（或 -1）代表深度價內，接近 0 代表深度價外。
        因資料量龐大（TXO 每月逾 200 筆），建議指定 contract_month 縮小範圍。

        回傳：指定條件下各履約價的 Delta 值與到期日

        Args:
            contract: 選擇權契約代碼，預設 TXO。留空則列出所有可用契約代碼。
            contract_month: 到期月份/週次，例如「202605」或「202605W1」。留空則列出可用月份。
            call_put: 篩選「買權」（CALL）或「賣權」（PUT），留空則顯示全部
        """
        deltas = option_deltas(_client)
        if not deltas:
            return "查無選擇權 Delta 資料"

        contract = contract.strip().upper()
        series = [d for d in deltas if d.contract == contract]
        if not series:
            contracts = sorted({d.contract for d in deltas})
            if not contract:
                return f"可用選擇權契約代碼（共 {len(contracts)} 種）：\n" + "、".join(contracts)
            return f"查無契約 {contract}。可用代碼：{', '.join(contracts[:30])}"

        contract_month = contract_month.strip().upper()
        if not contract_month:
            months = sorted({d.month for d in series})
            return (
                f"契約 {contract} 可用到期月份（共 {len(months)} 個）：\n"
                + "、".join(months)
                + "\n請指定 contract_month 參數以查詢 Delta 值。"
            )
        series = [d for d in series if d.month == contract_month]
        if not series:
            return f"查無 {contract} 在月份 {contract_month} 的 Delta 資料"
        settlement_day = series[0].settlement_day
        series = [d for d in series if is_side(d.side, call_put)]
        if not series:
            return f"查無 {contract} 在月份 {contract_month} 的{call_put} Delta 資料"

        return "\n".join([f"【選擇權 Delta 值】{contract} | 到期月份:{contract_month} | 結算日:{settlement_day}\n"] + [
            f"  {d.side} 履約價:{plain(d.strike):>8}  Delta:{plain(d.delta)}" for d in series])

    @mcp.tool
    @handle_api_errors()
    def get_options_oi_change() -> str:
        """查詢股價指數類選擇權（以台指選擇權 TXO 為主）每日未平倉量增減，顯示今日與前一交易日的未平倉量及變化量。
        未平倉大幅增加代表新部位建立，大幅減少代表部位了結或到期。

        回傳：今日未平倉量、前一交易日未平倉量及增減變化
        """
        oi = index_options_oi_change(_client)
        if oi is None:
            return "查無股價指數類選擇權未平倉量增減資料"
        direction = "" if oi.change is None else "▲ " if oi.change > 0 else "▼ " if oi.change < 0 else "─ "
        return (
            f"【股價指數類選擇權每日未平倉量增減】\n\n"
            f"今日（{oi.date}）未平倉量：{plain(oi.open_interest)}\n"
            f"前一交易日（{oi.previous_date}）未平倉量：{plain(oi.previous_open_interest)}\n"
            f"增減：{direction}{plain(oi.change)}"
        )
