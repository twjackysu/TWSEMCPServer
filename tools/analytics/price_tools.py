"""還原權息股價 and 技術指標 for one listed or OTC stock, computed from the exchanges' daily
prices and ex-rights results (see services/price_series.py).

Both reply with text and with the same data as structured content (``AdjustedPriceHistory``,
``TechnicalIndicators``; see toolkit/structured.py). Their size is bounded by the 12-month span and
the 60-day list."""

from dataclasses import dataclass
from datetime import date
from typing import Annotated, cast

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult
from pydantic import Field

from services.price_series import Bar, ExRightEvent, adjust_bars, fetch_daily_bars, fetch_exright_events, months_back
from toolkit import StockCode, YearMonth, handle_api_errors, output_schema, structured_reply
from utils import TWSEAPIClient, fixed
from utils.date_helper import month_span, taipei_today
from utils.deadline import time_budget
from utils.indicators import bollinger, kd, macd, rsi, sma

MAX_MONTHS = 12
DEFAULT_MONTHS = 3
MAX_DAYS = 60
# 60-day MA and MACD(26+9) need ~90 trading days of history before the first shown value.
INDICATOR_MONTHS = 7
MA_PERIODS = (5, 10, 20, 60)
# Time for one call's requests: one per month and market (up to 24) plus the ex-rights events.
PRICES_BUDGET = 90
BUDGET_HINT = "已查到的月份會快取，稍後再試會較快"

Code = Annotated[str, Field(description="股票代號")]
Name = Annotated[str, Field(description="公司簡稱")]
MarketName = Annotated[str, Field(description="上市 或 上櫃")]
Day = Annotated[date, Field(description="交易日（西元）")]


@dataclass(frozen=True)
class AdjustedBar:
    """一個交易日；價格已依該日之後到今天的每次除權息往前還原。"""

    day: Day
    open: Annotated[float | None, Field(description="還原開盤價（元）")]
    high: Annotated[float | None, Field(description="還原最高價（元）")]
    low: Annotated[float | None, Field(description="還原最低價（元）")]
    close: Annotated[float | None, Field(description="還原收盤價（元）")]
    raw_close: Annotated[float | None, Field(description="原始（未還原）收盤價（元）")]
    volume: Annotated[float, Field(description="成交量（股）")]


@dataclass(frozen=True)
class Adjustment:
    """一次除權息事件，以及套用到之前每個價格的還原因子。"""

    day: Annotated[date, Field(description="除權息交易日（西元）")]
    kind: Annotated[str, Field(description="除權、除息 或 權息")]
    close_before: Annotated[float, Field(description="除權息前收盤價（元）")]
    reference: Annotated[float, Field(description="除權息參考價（元）")]
    factor: Annotated[float, Field(description="還原因子＝參考價÷除權息前收盤價；之前的每個價格乘上它")]


@dataclass(frozen=True)
class AdjustedPriceHistory:
    """一檔股票的還原權息日K。"""

    code: Code
    name: Name
    market: MarketName
    adjustments: Annotated[list[Adjustment], Field(description="查詢期間第一天至今的除權息事件，由舊到新；空＝還原價等於原始價")]
    bars: Annotated[list[AdjustedBar], Field(description="每個交易日，由舊到新")]


@dataclass(frozen=True)
class IndicatorDay:
    """一個交易日的技術指標（歷史資料不足以計算的為 null）。"""

    day: Day
    close: Annotated[float, Field(description="收盤價（元；adjusted 為 true 時是還原權息價）")]
    ma5: Annotated[float | None, Field(description="5 日均線")]
    ma10: Annotated[float | None, Field(description="10 日均線")]
    ma20: Annotated[float | None, Field(description="20 日均線")]
    ma60: Annotated[float | None, Field(description="60 日均線")]
    k: Annotated[float | None, Field(description="KD(9,3,3) 的 K")]
    d: Annotated[float | None, Field(description="KD(9,3,3) 的 D")]
    rsi14: Annotated[float | None, Field(description="RSI(14)")]
    dif: Annotated[float | None, Field(description="MACD(12,26,9) 的 DIF")]
    macd: Annotated[float | None, Field(description="MACD(12,26,9) 的訊號線（DIF 的 9 日 EMA）")]
    osc: Annotated[float | None, Field(description="MACD 柱狀體＝DIF－MACD")]
    bollinger_upper: Annotated[float | None, Field(description="布林通道(20,2) 上軌")]
    bollinger_middle: Annotated[float | None, Field(description="布林通道(20,2) 中軌（20 日均線）")]
    bollinger_lower: Annotated[float | None, Field(description="布林通道(20,2) 下軌")]
    volume: Annotated[float, Field(description="成交量（股）")]
    volume_ma5: Annotated[float | None, Field(description="5 日均量（股）")]
    volume_ma20: Annotated[float | None, Field(description="20 日均量（股）")]


@dataclass(frozen=True)
class TechnicalIndicators:
    """一檔股票最近交易日的技術指標。"""

    code: Code
    name: Name
    market: MarketName
    adjusted: Annotated[bool, Field(description="是否以還原權息價計算")]
    sample_start: Annotated[date, Field(description="計算所用樣本的第一個交易日（西元）")]
    sample_days: Annotated[int, Field(description="計算所用樣本的交易日數")]
    days: Annotated[list[IndicatorDay], Field(description="最近的交易日，由舊到新；最後一筆是最新一日")]


def adjusted_history(code: str, name: str, market: str, bars: list[Bar], events: list[ExRightEvent]) -> AdjustedPriceHistory:
    return AdjustedPriceHistory(
        code=code, name=name, market=market,
        adjustments=[Adjustment(day=e.day, kind=e.kind, close_before=e.close_before, reference=e.reference, factor=e.factor)
                     for e in events],
        bars=[AdjustedBar(day=adj.day, open=adj.open, high=adj.high, low=adj.low, close=adj.close, raw_close=raw.close,
                          volume=raw.volume)
              for raw, adj in zip(bars, adjust_bars(bars, events), strict=True)],
    )


def format_history(r: AdjustedPriceHistory) -> str:
    lines = [f"【{r.name}({r.code}) {r.market} 還原權息日K {r.bars[0].day}～{r.bars[-1].day}】（共 {len(r.bars)} 個交易日）"]
    if r.adjustments:
        lines.append("還原事件: " + "；".join(
            f"{e.day} {e.kind} 前收 {e.close_before:g} → 參考價 {e.reference:g}（因子 {e.factor:.6f}）" for e in r.adjustments))
    else:
        lines.append("期間至今無除權息事件，還原價等於原始價")
    lines.append("")
    for bar in r.bars:
        lines.append(
            f"{bar.day} | 開:{fixed(bar.open)} 高:{fixed(bar.high)} 低:{fixed(bar.low)} 收:{fixed(bar.close)} | "
            f"原始收盤:{fixed(bar.raw_close)} | 量:{bar.volume:,.0f}"
        )
    return "\n".join(lines)


def indicator_days(bars: list[Bar], days: int) -> list[IndicatorDay]:
    """The indicators of the last ``days`` of ``bars``, each of which has a high, a low and a close."""
    closes = cast(list[float], [b.close for b in bars])
    highs = cast(list[float], [b.high for b in bars])
    lows = cast(list[float], [b.low for b in bars])
    volumes = [b.volume for b in bars]
    ma5, ma10, ma20, ma60 = (sma(closes, n) for n in MA_PERIODS)
    volume_ma5, volume_ma20 = sma(volumes, 5), sma(volumes, 20)
    k, d = kd(highs, lows, closes)
    rsi14 = rsi(closes, 14)
    dif, signal, osc = macd(closes)
    upper, middle, lower = bollinger(closes)
    return [
        IndicatorDay(
            day=bars[i].day, close=closes[i], ma5=ma5[i], ma10=ma10[i], ma20=ma20[i], ma60=ma60[i], k=k[i], d=d[i],
            rsi14=rsi14[i], dif=dif[i], macd=signal[i], osc=osc[i], bollinger_upper=upper[i], bollinger_middle=middle[i],
            bollinger_lower=lower[i], volume=volumes[i], volume_ma5=volume_ma5[i], volume_ma20=volume_ma20[i])
        for i in range(max(0, len(bars) - days), len(bars))
    ]


def _relation(a: float, b: float) -> str:
    return "高於" if a > b else "低於" if a < b else "等於"


def _versus(name_a: str, a: float | None, name_b: str, b: float | None) -> str:
    """「（K高於D）」, or "" when either is missing."""
    return "" if a is None or b is None else f"（{name_a}{_relation(a, b)}{name_b}）"


def _band(close: float, upper: float | None, lower: float | None) -> str:
    if upper is None or lower is None:
        return ""
    return f"（收盤{'在上軌之上' if close > upper else '在下軌之下' if close < lower else '在通道內'}）"


def format_indicators(r: TechnicalIndicators) -> str:
    last = r.days[-1]
    averages = zip(MA_PERIODS, (last.ma5, last.ma10, last.ma20, last.ma60), strict=True)
    lines = [
        f"【{r.name}({r.code}) {r.market} 技術指標 {last.day}】（{'還原權息價' if r.adjusted else '原始價'}，"
        f"樣本 {r.sample_days} 個交易日：{r.sample_start}～{last.day}）",
        f"收盤: {fixed(last.close)} | "
        + " | ".join(f"MA{n}: {fixed(ma)}{_versus('收盤', last.close, '', ma)}" for n, ma in averages),
        f"KD(9): K={fixed(last.k)} D={fixed(last.d)}{_versus('K', last.k, 'D', last.d)} | RSI(14): {fixed(last.rsi14)}",
        f"MACD: DIF={fixed(last.dif)} MACD={fixed(last.macd)} OSC={fixed(last.osc)}{_versus('DIF', last.dif, 'MACD', last.macd)}",
        f"布林(20,2): 上軌 {fixed(last.bollinger_upper)} / 中軌 {fixed(last.bollinger_middle)} / "
        f"下軌 {fixed(last.bollinger_lower)}{_band(last.close, last.bollinger_upper, last.bollinger_lower)}",
        f"成交量: {last.volume:,.0f} 股 | 5日均量 {fixed(last.volume_ma5, 0)} | 20日均量 {fixed(last.volume_ma20, 0)}",
        "",
        f"最近 {len(r.days)} 個交易日：",
    ]
    for row in r.days:
        lines.append(
            f"{row.day} | 收:{fixed(row.close)} MA5:{fixed(row.ma5)} MA20:{fixed(row.ma20)} | "
            f"K:{fixed(row.k)} D:{fixed(row.d)} | RSI:{fixed(row.rsi14)} | "
            f"DIF:{fixed(row.dif)} MACD:{fixed(row.macd)} OSC:{fixed(row.osc)}"
        )
    return "\n".join(lines)


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    @mcp.tool(output_schema=output_schema(AdjustedPriceHistory))
    @handle_api_errors()
    @time_budget(PRICES_BUDGET, BUDGET_HINT)
    def get_adjusted_price_history(code: StockCode, start_month: YearMonth = "", end_month: YearMonth = "") -> ToolResult:
        """查詢上市或上櫃股票的「還原權息」日K（還原股價）：把除權息造成的價格缺口還原，才能正確比較長期漲跌與報酬。
        以證交所／櫃買中心公告的除權息參考價計算還原因子（參考價÷除權息前收盤價），往前回溯調整。

        回傳：每個交易日的還原開高低收、原始收盤價、成交量（股），以及期間內套用的除權息事件與還原因子

        Args:
            code: 股票代號，例如 "2330"、"6488"（自動判斷上市或上櫃）
            start_month: 起始月份 西元 YYYYMM（選填，預設到 end_month 為止共 3 個月）
            end_month: 結束月份 西元 YYYYMM（選填，預設同 start_month；都留空＝本月）。區間最多 12 個月
        """
        months = month_span(start_month, end_month, MAX_MONTHS) if start_month else months_back(DEFAULT_MONTHS, end_month)
        market, name, bars = fetch_daily_bars(client, code, months)
        if not bars or market is None:  # market is None exactly when there are no bars
            raise ToolError(f"查無 {code} 在 {months[0][0]}-{months[0][1]:02d}～{months[-1][0]}-{months[-1][1]:02d} "
                            f"的上市／上櫃交易資料")

        # 還原要考慮查詢區間之後到今天的除權息，否則較早的價格會少乘後面的因子
        events = fetch_exright_events(client, market, code, bars[0].day, taipei_today().date())
        result = adjusted_history(code, name, market, bars, events)
        return structured_reply(format_history(result), result)

    @mcp.tool(output_schema=output_schema(TechnicalIndicators))
    @handle_api_errors()
    @time_budget(PRICES_BUDGET, BUDGET_HINT)
    def get_technical_indicators(code: StockCode, adjusted: bool = True, days: Annotated[int, Field(ge=1, le=MAX_DAYS)] = 10) -> ToolResult:
        """計算上市或上櫃股票的技術指標（以最近約半年的日K計算，預設使用還原權息價避免除權息缺口干擾）：
        均線 MA5/10/20/60、KD(9,3,3)、RSI(14)、MACD(12,26,9)、布林通道(20,2)、成交量均量。

        回傳：最新一日各指標數值與相對位置描述（收盤相對均線、K 與 D、DIF 與 MACD 的高低），
        以及最近 days 個交易日的收盤、MA5/MA20、K/D、RSI、DIF/MACD/OSC

        Args:
            code: 股票代號，例如 "2330"、"6488"（自動判斷上市或上櫃）
            adjusted: 是否使用還原權息價（預設 True）
            days: 列出最近幾個交易日的指標（預設 10，最多 60）
        """
        months = months_back(INDICATOR_MONTHS)
        market, name, bars = fetch_daily_bars(client, code, months)
        bars = [b for b in bars if None not in (b.high, b.low, b.close)]
        if len(bars) < 30 or market is None:  # market is None only when there are no bars
            raise ToolError(f"查無 {code} 足夠的上市／上櫃交易資料計算技術指標（僅 {len(bars)} 個交易日）")
        if adjusted:
            bars = adjust_bars(bars, fetch_exright_events(client, market, code, bars[0].day, taipei_today().date()))

        result = TechnicalIndicators(code=code, name=name, market=market, adjusted=adjusted, sample_start=bars[0].day,
                                     sample_days=len(bars), days=indicator_days(bars, days))
        return structured_reply(format_indicators(result), result)

