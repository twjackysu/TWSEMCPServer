"""Daily price series for one stock (listed or OTC) with optional ex-rights adjustment.

Sources, one request per calendar month:
- listed (TWSE): exchangeReport/STOCK_DAY (sources/twse/stock_day.py) — volume in shares
- OTC (TPEx):    www/zh-tw/afterTrading/tradingStock (sources/tpex/trading_stock.py) — volume in lots (張),
  converted to shares
A listed code without trades in the newest month (halted, or a month that has just begun) is told from one that does
not exist by rwd/zh/afterTrading/FMSRFK (sources/twse/fmsrfk.py), which has a whole year's trading months in one reply.
Ex-rights/dividend results (one request for the whole span):
- listed: rwd/zh/exRight/TWT49U (sources/twse/twt49u.py)
- OTC:    www/zh-tw/bulletin/exDailyQ (sources/tpex/ex_daily_q.py)
Both give 除權息前收盤價 and 除權息參考價 (``close_before``, ``reference``); the ratio reference/close-before
is the factor by which every earlier price is multiplied for a backward-adjusted (還原權息) series.
"""

from dataclasses import dataclass, replace
from datetime import date

from sources.tpex.ex_daily_q import otc_exright_results
from sources.tpex.trading_stock import TradingStockRow, trading_stock_month
from sources.twse.fmsrfk import monthly_trading
from sources.twse.stock_day import StockDayRow, stock_day_month
from sources.twse.twt49u import exright_results
from utils.api_client import TWSEAPIClient
from utils.constants import LISTED, OTC
from utils.date_helper import taipei_today
from utils.parse import float_or_none


@dataclass(frozen=True)
class Bar:
    day: date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: float  # shares


@dataclass(frozen=True)
class ExRightEvent:
    day: date
    close_before: float
    reference: float
    kind: str  # 除權 / 除息 / 權息

    @property
    def factor(self) -> float:
        return self.reference / self.close_before


def months_back(count: int, end: date | None = None) -> list[tuple[int, int]]:
    """The last ``count`` calendar months up to ``end`` (default: this month), oldest first."""
    end = end or taipei_today().date()
    y, m = end.year, end.month
    out = []
    for _ in range(count):
        out.append((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def _bar(r: StockDayRow | TradingStockRow, shares: int | None) -> Bar:
    return Bar(r.day, float_or_none(r.open), float_or_none(r.high), float_or_none(r.low), float_or_none(r.close), float(shares or 0))


def _month_bars(client: TWSEAPIClient, market: str, code: str, month: tuple[int, int]) -> tuple[str, list[Bar]] | None:
    """(name, bars) of ``code`` in one month on ``market``, or None: on 上櫃 for a code it does not have, on 上市 also
    for a month without trades (STOCK_DAY answers both alike)."""
    if market == LISTED:
        listed = stock_day_month(client, code, *month)
        return listed and (listed.name, [_bar(r, r.volume) for r in listed.rows])
    otc = trading_stock_month(client, code, *month)
    return otc and (otc.name, [_bar(r, (r.lots or 0) * 1000) for r in otc.rows])


def _listed_months(client: TWSEAPIClient, code: str, months: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Those of ``months`` in which ``code`` traded on TWSE: none for a code it does not have. One request per year."""
    traded: set[tuple[int, int]] = set()
    for year in {y for y, _ in months}:
        report = monthly_trading(client, code, f"{year}0101")
        if report is not None:
            traded |= {(m.year + 1911, m.month) for m in report.months}
    return [m for m in months if m in traded]


def fetch_daily_bars(client: TWSEAPIClient, code: str, months: list[tuple[int, int]]) -> tuple[str | None, str, list[Bar]]:
    """Daily bars for ``months`` (oldest first). Returns (market, name, bars) or (None, "", [])
    when the code traded on neither market in them.

    The newest month decides the market, listed first, then OTC; a code neither has costs at most four requests.
    """
    *older, newest = months
    market, found = LISTED, _month_bars(client, LISTED, code, newest)
    if found is None:
        market, found = OTC, _month_bars(client, OTC, code, newest)
    if found is None:
        market, found, older = LISTED, ("", []), _listed_months(client, code, older)
    name, bars = found
    for month in older:
        earlier = _month_bars(client, market, code, month)
        if earlier is not None:
            name = name or earlier[0]
            bars = bars + earlier[1]
    return (market, name, sorted(bars, key=lambda b: b.day)) if bars else (None, "", [])


def fetch_exright_events(client: TWSEAPIClient, market: str, code: str, start: date, end: date) -> list[ExRightEvent]:
    """Ex-rights / ex-dividend results for ``code`` between ``start`` and ``end``."""
    results = (exright_results(client, start, end).results if market == LISTED
               else otc_exright_results(client, start, end).results)
    events = [ExRightEvent(r.day, float(r.close_before), float(r.reference), r.kind)
              for r in results if r.code == code and r.close_before and r.reference]
    return sorted(events, key=lambda e: e.day)


def adjust_bars(bars: list[Bar], events: list[ExRightEvent]) -> list[Bar]:
    """Backward-adjust prices: each bar before an ex-date is multiplied by that event's factor."""
    out = []
    for b in bars:
        factor = 1.0
        for e in events:
            if b.day < e.day:
                factor *= e.factor
        if factor == 1.0:
            out.append(b)
            continue
        out.append(replace(b, open=_scaled(b.open, factor), high=_scaled(b.high, factor),
                           low=_scaled(b.low, factor), close=_scaled(b.close, factor)))
    return out


def _scaled(price: float | None, factor: float) -> float | None:
    return None if price is None else round(price * factor, 4)
