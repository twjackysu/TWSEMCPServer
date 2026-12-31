"""Date utilities: ROC (Republic of China) / AD (Anno Domini) conversion, and today in Taiwan.

Taiwan uses the ROC calendar where year = AD year - 1911.
TWSE legacy APIs return dates in ROC format (e.g., "114/01/02" for 2025-01-02).
"""

import calendar
from datetime import date, datetime, timedelta, timezone

from .errors import InvalidArgument

_TAIPEI = timezone(timedelta(hours=8))

# How many calendar days a walk back to "the latest day with data" covers, today included. The longest
# closure is Lunar New Year: in 2026 the market traded on 02-11 and next on 02-23, so before the 02-23 data
# is published the latest day is the 13th one looked at.
LATEST_LOOKBACK_DAYS = 15


def taipei_today() -> datetime:
    """Today's date in Taiwan (the server may run in another timezone)."""
    now = datetime.now(_TAIPEI)
    return datetime(now.year, now.month, now.day)


def current_roc_year() -> int:
    """The ROC year it is in Taiwan now: 115 in 2026."""
    return taipei_today().year - 1911


# Tools take every date as a Gregorian (西元) YYYYMMDD string (toolkit.TradingDate validates it);
# these turn such a string into what an upstream wants. Keep each upstream's exact form here, so a
# request never changes because a tool started converting dates another way.

def roc_year_of(ymd: str) -> int:
    """'20260930' → 115."""
    return int(ymd[:4]) - 1911


def roc_date(ymd: str, sep: str = "/") -> str:
    """'20260930' → '115/09/30' (sep "/", how MOPS prints 發言日期) or '1150930' (sep "", what MOPS
    t35sc09 and the TWSE news list use). The compact form pads the year to three digits ('0991231'),
    as those endpoints do; the separated form does not ('99/12/31')."""
    if not sep:
        return f"{roc_year_of(ymd):03d}{ymd[4:]}"
    return f"{roc_year_of(ymd)}{sep}{ymd[4:6]}{sep}{ymd[6:]}"


# A day in the forms the sources print one, for a reply that shows it as published.

def roc_slash(day: date) -> str:
    """date(2005, 1, 3) → '94/01/03'."""
    return f"{day.year - 1911}/{day:%m/%d}"


def roc_day(day: date) -> str:
    """date(2005, 1, 3) → ' 94/01/03': a day the way TWSE's monthly reports (FMTQIK, MI_5MINS_HIST) print it,
    the ROC year right-aligned to three places ('114/01/02' from 2011)."""
    return f"{roc_slash(day):>9}"


def roc_long(day: date) -> str:
    """date(2005, 1, 3) → '94年01月03日' (TWT49U)."""
    return f"{day.year - 1911}年{day:%m}月{day:%d}日"


def slash_date(ymd: str) -> str:
    """'20260930' → '2026/09/30', the form TPEx's website endpoints take."""
    return f"{ymd[:4]}/{ymd[4:6]}/{ymd[6:]}"


def month_bounds(ymd: str) -> tuple[str, str]:
    """'20240210' → ('20240201', '20240229'): the first and last day of its month."""
    last = calendar.monthrange(int(ymd[:4]), int(ymd[4:6]))[1]
    return f"{ymd[:6]}01", f"{ymd[:6]}{last:02d}"


def check_order(start: str, end: str) -> None:
    """``InvalidArgument`` when ``start`` is after ``end`` (both YYYYMMDD): sources answer such a range with nothing,
    which would read as 查無."""
    if start > end:
        raise InvalidArgument(f"起始日期 {start} 不可晚於結束日期 {end}")


def month_span(start: str, end: str, max_months: int) -> list[tuple[int, int]]:
    """Every (year, month) from ``start`` to ``end`` (YYYYMM; one given alone is that month), oldest first.

    ``InvalidArgument`` for a value that is not a month, a start after the end, or a span over ``max_months``.
    """
    start, end = start or end, end or start
    try:
        # strptime alone would read "20261" + "01" as 2026-10-01
        first, last = (datetime.strptime(f"{ym[:4]}-{ym[4:]}-01", "%Y-%m-%d") for ym in (start, end))
        if len(start) != 6 or len(end) != 6:
            raise ValueError
    except ValueError:
        raise InvalidArgument("月份格式錯誤，請使用 YYYYMM（西元），例如 \"202601\"") from None
    count = (last.year - first.year) * 12 + last.month - first.month + 1
    if count < 1:
        raise InvalidArgument("起始月份不可晚於結束月份")
    if count > max_months:
        raise InvalidArgument(f"查詢區間最多 {max_months} 個月（目前 {count} 個月），請縮小範圍")
    months = range(first.year * 12 + first.month - 1, last.year * 12 + last.month)
    return [(m // 12, m % 12 + 1) for m in months]


def parse_roc_date(text: str) -> date | None:
    """'115/09/01', '115年09月01日' or '1150901' → date(2026, 9, 1); None when it is not such a date."""
    text = str(text).strip()
    if text.isdigit():
        parts = [text[:-4], text[-4:-2], text[-2:]]
    else:
        parts = text.replace("年", "/").replace("月", "/").replace("日", "").split("/")
    try:
        year, month, day = map(int, parts)
        # A Gregorian year is a source that changed its calendar, not the year 3937.
        return date(year + 1911, month, day) if year < 1000 else None
    except ValueError:
        return None
