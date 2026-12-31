"""集保戶股權分散表 (shareholding distribution by holding size), latest week or a weekly trend.

Two TDCC sources behind one tool, each read through its gateway:
- ``sources.tdcc.opendata``: one CSV with every security for the latest week. One cached request,
  no session -- used for the latest week.
- ``sources.tdcc.qry_stock``: the public query page, one security at a time, any of the last ~51
  weeks, through a stateful form (one POST per week, each with the token the previous reply
  issued). Used for ``weeks`` > 1.

Both agree on levels 1-15 and the total; only 差異數調整 differs, so the trend view never uses it.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from sources.tdcc.levels import LevelHolding
from sources.tdcc.opendata import latest_distribution
from sources.tdcc.qry_stock import StockQuery, WeekDistribution
from toolkit import StockCode, handle_api_errors
from utils import TWSEAPIClient, plain
from utils.deadline import time_budget
from utils.response_cache import ExpiringCache

# Each week costs one POST (plus 0.5 s of client throttling), so keep a call to about a quarter.
MAX_WEEKS = 13
# A past week never changes: kept for a day, 2,048 of them being a quarter of ~150 stocks.
MAX_CACHED_WEEKS = 2048
WEEK_CACHE_TTL = 24 * 3600
# Time for a trend's requests (utils/deadline.py). 13 weeks normally take under 10 s; each of
# the up to 14 requests may wait 60 s on a slow site.
TREND_BUDGET = 90

# 持股分級 1-17. Levels 1-15 are holding-size brackets in shares (1 張 = 1,000 股),
# 16 is TDCC's 差異數調整 (reconciliation with the share register), 17 is the total.
LEVELS = {
    1: "1-999股",
    2: "1-5張",
    3: "5-10張",
    4: "10-15張",
    5: "15-20張",
    6: "20-30張",
    7: "30-40張",
    8: "40-50張",
    9: "50-100張",
    10: "100-200張",
    11: "200-400張",
    12: "400-600張",
    13: "600-800張",
    14: "800-1000張",
    15: "1000張以上",
    16: "差異數調整",
    17: "合計",
}
BIG_HOLDER_LEVELS = (15,)  # 1000 張以上
BIG_HOLDER_400_LEVELS = (12, 13, 14, 15)
SMALL_HOLDER_LEVELS = (1, 2, 3)  # 10 張以下


@dataclass(frozen=True)
class Group:
    """The holders of several levels together."""
    people: int
    pct: Decimal  # of the depository

    @classmethod
    def of(cls, holdings: list[LevelHolding], levels: tuple[int, ...]) -> "Group":
        present = [h for h in holdings if h.level in levels]
        return cls(sum(h.people for h in present), sum((h.pct for h in present), Decimal(0)))

    def __str__(self) -> str:
        return f"{self.pct:.2f}%（{self.people:,} 人）"


@dataclass(frozen=True)
class Concentration:
    """The groups people watch: 千張大戶, 400張以上 and 10張以下."""
    big: Group
    big_400: Group
    small: Group

    @classmethod
    def of(cls, holdings: list[LevelHolding]) -> "Concentration":
        return cls(big=Group.of(holdings, BIG_HOLDER_LEVELS), big_400=Group.of(holdings, BIG_HOLDER_400_LEVELS),
                   small=Group.of(holdings, SMALL_HOLDER_LEVELS))


def summarize(levels: list[LevelHolding]) -> str:
    """Render one security's level rows plus big/small-holder ratios."""
    by_level = {h.level: h for h in levels}
    lines = []
    for level, label in LEVELS.items():
        h = by_level.get(level)
        if h:
            lines.append(f"{label}: 人數 {h.people:,} | 股數 {h.shares:,} | 占比 {plain(h.pct)}%")
    c = Concentration.of(levels)
    lines.append("")
    lines.append(f"千張大戶（1000張以上）: {c.big}| 400張以上大戶: {c.big_400}| 10張以下散戶: {c.small}")
    return "\n".join(lines)


def format_trend(code: str, weekly: list[tuple[str, WeekDistribution]], queried: list[str]) -> str:
    """Newest-first trend lines with the change against the previous (older) week shown.

    ``queried`` is every week asked for, newest first. When a week in between had no data the
    comparison is against an older week, and the label names that week instead of 較前週.
    """
    lines = [f"【{code} 集保股權分散週趨勢】（共 {len(weekly)} 週，由新到舊；pp＝百分點）\n"]
    groups = [Concentration.of(week.levels) for _, week in weekly]
    for i, ((date, week), now) in enumerate(zip(weekly, groups, strict=True)):
        line = (f"{date[:4]}-{date[4:6]}-{date[6:]} | 總人數 {week.total.people:,} | 千張大戶 {now.big}| "
                f"400張以上 {now.big_400}| 10張以下 {now.small}")
        if i + 1 < len(weekly):
            prev_date, prev = weekly[i + 1][0], groups[i + 1]
            adjacent = queried.index(prev_date) == queried.index(date) + 1
            label = "較前週" if adjacent else f"較 {prev_date[4:6]}-{prev_date[6:]}"
            line += (
                f" | {label}: 千張大戶 {now.big.pct - prev.big.pct:+.2f}pp（{now.big.people - prev.big.people:+,} 人）、"
                f"400張以上 {now.big_400.pct - prev.big_400.pct:+.2f}pp、"
                f"10張以下 {now.small.pct - prev.small.pct:+.2f}pp（{now.small.people - prev.small.people:+,} 人）"
            )
        lines.append(line)
    return "\n".join(lines)


def register_tools(mcp: FastMCP, client: TWSEAPIClient) -> None:
    """Register TDCC shareholding distribution tools."""
    cached_weeks: ExpiringCache[WeekDistribution] = ExpiringCache(max_entries=MAX_CACHED_WEEKS)

    def _latest_week_table(code: str) -> str:
        dist = latest_distribution(client, code)
        if dist is None:
            return f"查無證券代號 {code} 的集保股權分散資料"
        header = f"【{code} 集保戶股權分散表】資料日期: {dist.date.isoformat()}\n"
        return header + summarize(dist.levels)

    @time_budget(TREND_BUDGET, "已查到的週次會留在快取，可稍後再試或減少 weeks")
    def _weekly_trend(code: str, weeks: int) -> str:
        weekly: list[tuple[str, WeekDistribution]] = []
        with StockQuery(client) as query:
            for date in query.dates[:weeks]:
                week = cached_weeks.get(f"{code} {date}", WEEK_CACHE_TTL)
                if week is None:
                    week = query.week(code, date)
                    if week is None:  # 查無此資料
                        if not weekly:
                            break  # nothing in the newest week: an unknown code, not worth asking every week
                        continue
                    cached_weeks.put(f"{code} {date}", week, WEEK_CACHE_TTL)
                weekly.append((date, week))
        if not weekly:
            return f"查無證券代號 {code} 的集保股權分散資料"
        return format_trend(code, weekly, query.dates[:weeks])

    @mcp.tool
    @handle_api_errors()
    def get_shareholding_distribution(code: StockCode, weeks: Annotated[int, Field(ge=1, le=MAX_WEEKS)] = 1) -> str:
        """查詢個股「集保戶股權分散表」，觀察籌碼集中度：預設最新一週的完整級距表；
        weeks > 1 時改為逐週趨勢（最多 13 週）：每週的總人數、千張大戶／400張以上／10張以下散戶的
        持股比例與人數，以及較前一週的增減，可看出大戶是在增持還是減持。
        資料來自臺灣集中保管結算所，每週更新（通常週五／週六公布前一個交易週的資料），
        上市、上櫃、興櫃、ETF 皆可查。

        回傳：weeks=1：資料日期、17 個持股分級的人數／股數／占比，以及大戶／散戶摘要；
        weeks>1：由新到舊每週的大戶與散戶持股比例、人數與週變化

        Args:
            code: 證券代號，例如 "2330"、"0050"
            weeks: 週數（預設 1＝最新一週的完整 17 級距表；2～13＝逐週趨勢，每多一週多一次查詢，較慢）
        """
        return _latest_week_table(code) if weeks == 1 else _weekly_trend(code, weeks)
