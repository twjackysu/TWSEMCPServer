"""Date utilities: ROC (Republic of China) / AD (Anno Domini) conversion, and today in Taiwan.

Taiwan uses the ROC calendar where year = AD year - 1911.
TWSE legacy APIs return dates in ROC format (e.g., "114/01/02" for 2025-01-02).
"""

import calendar
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional, Tuple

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


def roc_day(day: date) -> str:
    """date(2005, 1, 3) → ' 94/01/03': a day the way TWSE's monthly reports (FMTQIK, MI_5MINS_HIST) print it,
    the ROC year right-aligned to three places ('114/01/02' from 2011)."""
    return f"{roc_date(f'{day:%Y%m%d}'):>9}"


def slash_date(ymd: str) -> str:
    """'20260930' → '2026/09/30', the form TPEx's website endpoints take."""
    return f"{ymd[:4]}/{ymd[4:6]}/{ymd[6:]}"


def month_bounds(ymd: str) -> Tuple[str, str]:
    """'20240210' → ('20240201', '20240229'): the first and last day of its month."""
    last = calendar.monthrange(int(ymd[:4]), int(ymd[4:6]))[1]
    return f"{ymd[:6]}01", f"{ymd[:6]}{last:02d}"


def month_span(start: str, end: str, max_months: int) -> List[Tuple[int, int]]:
    """Every (year, month) from ``start`` to ``end`` (YYYYMM; ``end`` "" means ``start``), oldest first.

    ``InvalidArgument`` for a value that is not a month, a start after the end, or a span over ``max_months``.
    """
    try:
        # strptime alone would read "20261" + "01" as 2026-10-01
        first, last = (datetime.strptime(f"{ym[:4]}-{ym[4:]}-01", "%Y-%m-%d") for ym in (start, end or start))
        if len(start) != 6 or len(end or start) != 6:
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


def parse_roc_date(text: str) -> Optional[date]:
    """'115/09/01' or '115年09月01日' → date(2026, 9, 1); None when it is not such a date."""
    parts = str(text).replace("年", "/").replace("月", "/").replace("日", "").strip().split("/")
    try:
        return date(int(parts[0]) + 1911, int(parts[1]), int(parts[2]))
    except (ValueError, IndexError):
        return None


def roc_to_ad(roc_date: str) -> str:
    """
    Convert ROC date to AD date.

    Args:
        roc_date: ROC date string, e.g. "114/01/02" or "1140102"

    Returns:
        AD date string in "YYYY-MM-DD" format, e.g. "2025-01-02"
    """
    roc_date = roc_date.strip()

    if "/" in roc_date:
        parts = roc_date.split("/")
        roc_year = int(parts[0])
        month = parts[1]
        day = parts[2]
    else:
        # Format: "1140102" (7 digits: YYY + MM + DD)
        roc_year = int(roc_date[:-4])
        month = roc_date[-4:-2]
        day = roc_date[-2:]

    ad_year = roc_year + 1911
    return f"{ad_year}-{month}-{day}"
