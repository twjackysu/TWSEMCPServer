"""Futures intraday bars from TAIFEX tick data (每筆成交), any of the last 30 trading days.

The day's trades come from ``sources.taifex.ticks`` (one zip per trading day, night session
then day session). The openapi TimeAndSalesData endpoint has the same rows for the latest day
only, as one ~220 MB JSON body, so it is not used.

成交數量(B+S) counts both sides of each trade, so contracts = sum / 2. Measured 2026-10-16
against the daily market report: the night session matches within 0.3%; the day session is
~12% lower because legs filled from calendar-spread orders are not in the tick file.
"""

from collections.abc import Collection
from typing import Literal

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from sources.taifex.openapi import stock_futures
from sources.taifex.ticks import Trade, products, ticks_cache_ttl, trades, trading_days
from toolkit import TradingDate, handle_api_errors
from utils import TWSEAPIClient
from utils.deadline import time_budget
from utils.response_cache import ExpiringCache
from utils.taifex import is_stock_code

Interval = Literal[1, 5, 15, 30, 60]
Session = Literal["day", "night", "all"]  # SESSIONS
SESSIONS = {"day": "日盤", "night": "夜盤", "all": "夜盤＋日盤"}
DAY_START, DAY_END = 8 * 60 + 45, 13 * 60 + 45  # minutes since midnight
NIGHT_START, NIGHT_END = 15 * 60, 5 * 60
MAX_BARS = 300
# Parsed trades kept between calls, ~150 bytes each: 300,000 are ~45 MB, about four trading days of TX (~77,000 a day).
MAX_CACHED_TRADES = 300_000
# Time for one call's requests (utils/deadline.py): the page plus up to three zips (looking for
# a day that already has its day session). Normally a few seconds; each zip may wait up to 120 s.
INTRADAY_BUDGET = 120


def session_of(hhmmss: int) -> str:
    minutes = hhmmss // 10000 * 60 + hhmmss // 100 % 100
    return "day" if DAY_START <= minutes <= DAY_END else "night"


def _contracts(volume: float) -> str:
    return f"{volume / 2:,.0f}"


def build_bars(ticks: list[Trade], interval: int, start_minute: int, end_minute: int) -> list[dict]:
    """Bucket chronologically ordered ticks into OHLCV bars aligned to the session start.

    The closing call auction prints exactly at the session end (13:45:00); it closes the last
    bar instead of opening a one-trade bar of its own.
    """
    bars: dict[tuple[str, int], dict] = {}
    length = (end_minute - start_minute) % (24 * 60)
    for date, _month, hhmmss, price, volume in ticks:
        minutes = hhmmss // 10000 * 60 + hhmmss // 100 % 100
        offset = min((minutes - start_minute) % (24 * 60), length - 1)
        bucket = (start_minute + offset // interval * interval) % (24 * 60)
        # Night bars after midnight belong to the next calendar date.
        key = (date, bucket)
        bar = bars.get(key)
        if bar is None:
            bars[key] = {"date": date, "minute": bucket, "open": price, "high": price, "low": price,
                         "close": price, "volume": volume}
        else:
            bar["high"] = max(bar["high"], price)
            bar["low"] = min(bar["low"], price)
            bar["close"] = price
            bar["volume"] += volume
    return list(bars.values())


def summarize(ticks: list[Trade]) -> str:
    first, last = ticks[0], ticks[-1]
    high = max(ticks, key=lambda t: t.price)
    low = min(ticks, key=lambda t: t.price)
    total = sum(t.volume for t in ticks)
    vwap = sum(t.price * t.volume for t in ticks) / total if total else 0

    def clock(t: Trade) -> str:
        return f"{t.time // 10000:02d}:{t.time // 100 % 100:02d}:{t.time % 100:02d}"

    swing = high.price - low.price
    return (
        f"開 {first.price:g}（{clock(first)}）｜高 {high.price:g}（{clock(high)}）｜低 {low.price:g}（{clock(low)}）｜"
        f"收 {last.price:g}（{clock(last)}）｜振幅 {swing:g} 點（{swing / low.price * 100:.2f}%）｜"
        f"均價 {vwap:,.1f}｜成交 {_contracts(total)} 口、{len(ticks):,} 筆"
    )


def format_session(label: str, ticks: list[Trade], interval: int, start_minute: int, end_minute: int) -> list[str]:
    bars = build_bars(ticks, interval, start_minute, end_minute)
    lines = [f"▍{label}", summarize(ticks)]
    busiest = sorted(bars, key=lambda b: b["volume"], reverse=True)[:3]
    lines.append("成交最集中: " + "、".join(f"{b['minute'] // 60:02d}:{b['minute'] % 60:02d}（{_contracts(b['volume'])} 口）" for b in busiest))
    shown = bars[:MAX_BARS]
    lines.append(f"\n{interval} 分K（共 {len(bars)} 根{f'，僅列前 {MAX_BARS} 根，請加大 interval' if len(bars) > MAX_BARS else ''}）：")
    prev_close = None
    for b in shown:
        change = f" | {b['close'] - prev_close:+g}" if prev_close is not None else ""
        lines.append(f"{b['minute'] // 60:02d}:{b['minute'] % 60:02d} | 開 {b['open']:g} 高 {b['high']:g} 低 {b['low']:g} "
                     f"收 {b['close']:g} | 量 {_contracts(b['volume'])} 口{change}")
        prev_close = b["close"]
    return lines


class ParsedDays:
    """Parsed ticks of the (trading day, contract) pairs asked for lately, shared by concurrent calls."""

    def __init__(self, client: TWSEAPIClient):
        self._client = client
        self._parsed: ExpiringCache[list[Trade]] = ExpiringCache(max_size=MAX_CACHED_TRADES, size_of=len)

    def ticks(self, day: str, contracts: Collection[str]) -> dict[str, list[Trade]]:
        """``day``'s trades of each of ``contracts``; those not in the cache are read in one pass over the file."""
        ttl = ticks_cache_ttl(day)
        cached = {c: self._parsed.get(f"{day} {c}", ttl) for c in contracts}
        # Two calls missing the same key both parse; the zip itself is fetched once.
        missing = [c for c, ticks in cached.items() if ticks is None]
        parsed = trades(self._client, day, missing) if missing else {}
        for contract, ticks in parsed.items():
            self._parsed.put(f"{day} {contract}", ticks, ttl)
        return {c: parsed[c] if ticks is None else ticks for c, ticks in cached.items()}

    def latest_day(self, days: list[str], session: str, contracts: Collection[str] = ()) -> str:
        """The newest of ``days`` that has ``session``. Before the day session opens, the newest file holds only the
        night session of the evening before; TX tells which day already has its day session (the file's last trades).
        ``contracts``: what the caller reads next, parsed in the same pass."""
        if session == "night":
            return days[0]
        for day in days[:3]:
            tx = self.ticks(day, {"TX", *contracts})["TX"]
            if tx and session_of(tx[-1].time) == "day":
                return day
        return days[0]


def busiest_month(ticks: list[Trade]) -> str:
    volume: dict[str, int] = {}
    for t in ticks:
        volume[t.month] = volume.get(t.month, 0) + t.volume
    return max(volume, key=lambda m: volume[m])


def register_tools(mcp: FastMCP, client: TWSEAPIClient | None = None) -> None:
    """Register the futures intraday tool."""
    _client = client or TWSEAPIClient.get_instance()
    parsed = ParsedDays(_client)

    @mcp.tool
    @handle_api_errors()
    @time_budget(INTRADAY_BUDGET, "已下載的交易日會快取，稍後再試會較快")
    def get_futures_intraday(contract: str = "TX", date: TradingDate = "", interval: Interval = 5, session: Session = "day",
                             month: str = "") -> str:
        """查詢期貨「盤中走勢」：由期交所每筆成交資料彙總成分鐘 K 線（分K），看一整天的多空拉鋸，
        而不只是收盤價。可查最近 30 個交易日（日盤 08:45–13:45、夜盤 15:00–次日 05:00）。
        列出當日開高低收與高低點出現時間、振幅、均價、成交最集中的時段，以及每根 K 線。

        回傳：各時段的開高低收（含時間）、振幅、均價、成交口數與筆數、成交最集中的 3 個時段，以及每根 K 線

        Args:
            contract: 期貨商品代號，預設 TX（臺股期貨）；也可填 MTX、TMF、TE、TF，
                或股票／ETF 代號（例如 "2330"），會自動換成對應的股票期貨。留空則列出當日所有商品代號
            date: 交易日 西元 YYYYMMDD（選填，留空＝最近一個交易日）；夜盤屬於隔天的交易日
            interval: K 線分鐘數，1、5（預設）、15、30、60
            session: day（日盤，預設）、night（夜盤）、all（夜盤＋日盤）
            month: 到期月份，例如 "202611"、"202610W4"（選填，留空＝當日成交量最大的月份，通常是近月）
        """
        days = trading_days(_client)
        day = date
        if day and day not in days:
            raise ToolError(f"只能查最近 30 個交易日：{days[-1]}～{days[0]}（{day} 不在範圍內或非交易日）")

        contract = contract.strip().upper()
        matches = stock_futures(_client, contract) if is_stock_code(contract) else []
        if is_stock_code(contract) and not matches:
            return f"{contract} 沒有股票期貨"
        contracts = [m.contract for m in matches] or ([contract] if contract else [])
        day = day or parsed.latest_day(days, session, contracts)
        if not contract:
            codes = products(_client, day)
            return f"{day} 有成交的期貨商品代號（共 {len(codes)} 種）：\n" + "、".join(codes)

        note, by_contract = "", parsed.ticks(day, contracts)
        if matches:
            # 標準型與小型契約同一標的、同一價格：取當日成交筆數多的那一個
            _count, chosen = max((len(ticks), c) for c, ticks in by_contract.items())
            others = "、".join(m.contract for m in matches if m.contract != chosen)
            note = f"（{contract} {matches[0].stock_name} 的股票期貨{'；另有 ' + others if others else ''}）"
            contract = chosen

        ticks = by_contract[contract]
        if not ticks:
            return f"{day} 查無 {contract} 的成交資料（留空 contract 可列出當日商品代號）"
        month = month.strip().upper() or busiest_month(ticks)
        ticks = [t for t in ticks if t.month == month]
        if not ticks:
            return f"{day} 查無 {contract} {month} 的成交資料"

        lines = [f"【{contract} {month} 盤中走勢】交易日 {day[:4]}-{day[4:6]}-{day[6:]}｜{SESSIONS[session]}｜{interval} 分K{note}",
                 "（成交口數＝買賣雙邊合計÷2；不含價差單拆出的單腿成交，日盤會比每日行情的成交量少約一成）\n"]
        for name in ("night", "day") if session == "all" else (session,):
            part = [t for t in ticks if session_of(t.time) == name]
            if not part:
                lines.append(f"▍{SESSIONS[name]}：無成交\n")
                continue
            start, end = (DAY_START, DAY_END) if name == "day" else (NIGHT_START, NIGHT_END)
            lines += format_session(SESSIONS[name], part, interval, start, end) + [""]
        return "\n".join(lines).rstrip()
