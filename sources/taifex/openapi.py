"""TAIFEX OpenAPI (``https://openapi.taifex.com.tw/v1/<endpoint>``): the endpoints with no counterpart among the website's
download pages.

Every reply is a list of objects with English names and string values, no parameters, the latest data only::

    DailyOptionsDelta               [{"Contract": "CAO", "CallPut": "買權", "ContractMonth(Week)": "202701W1",
                                      "StrikePrice": "150.0", "Delta": "0.9863", "ContractSettlementDay": "20270106"}, …]
    va01                            [{"Date": "20261230", "OpenInterest": "101755", "PreviousDay": "20261229",
                                      "PreviousDayOpenInterest": "162594", "Change": "-60839"}]
    IndexFuturesAndOptionsMargining [{"Contract": "臺股期貨", "ClearingMargin": "519000", "MaintenanceMargin": "538000",
                                      "InitialMargin": "701000", "Date": "20261230"}, …]
    SingleStockFuturesMargining     [{"Contract": "CAF", "UnderlyingSecurityCode": "1303", "ContractName": "南亞期貨", …,
                                      "GroupLevel": "級距3", "ClearingMarginRate": "15.00%", …, "Date": "20261230"}, …]
    AnnualTradingVolume             [{"YYYY": "1998", "Contract": "TX", "ContractName": "臺股期貨", "Volume": "277908",
                                      "NumberOfTradingDays": "125", "AvgDailyTradingVolume": "2223", …}, …]
    MonthlyTradingStatisticsFutures / …Options (same columns)
                                    [{"YYYYMM": "202611", "ContactName": "股價指數期貨", "TotalVolume": "28675352",
                                      "Brokers-Individual(Buy)": "13508916", …, "MonthEndOpenInterest": "249312"}, …]
    SSFLists                        [{"Contract": "CAF", "UnderlyingStock": "南亞塑膠工業股份有限公司", "StockCode": "1303",
                                      "StockName": "南亞", "Type": "上市普通股標的證券"}, …]

The site needs a browser-like User-Agent (``TAIFEX_HEADERS``) and now and then answers in CSV for a few minutes even so,
which the client reports as a body that is not JSON. What each investor group of the monthly statistics is comes from
the swagger file (``/swagger.json``): "ProprietaryTraders" is 期貨自營商, "…-SecuritiesDealers" is 證券自營.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

from utils.api_client import TWSEAPIClient
from utils.parse import decimal_or_none, int_or_none
from utils.taifex import TAIFEX_HEADERS

from ..caching import LATEST_DAY_CACHE_TTL
from ..replies import json_records

BASE_URL = "https://openapi.taifex.com.tw/v1"
# The list of stock futures changes a few times a year; a stock code is looked up in it on every query.
SSF_LISTS_CACHE_TTL = 6 * 3600

Market = Literal["futures", "options"]
MONTHLY_STATISTICS = {"futures": "MonthlyTradingStatisticsFutures", "options": "MonthlyTradingStatisticsOptions"}
# Investor groups of the monthly statistics: the column's name, and what the swagger file calls it.
INVESTORS = (
    ("Brokers-Individual", "自然人（散戶）"),
    ("ProprietaryTraders", "期貨自營商"),
    ("Brokers-InstutionalInvestors-SecuritiesDealers", "證券自營商"),
    ("Brokers-InstutionalInvestors-SecuritiesInvestmentTrust", "證券投信"),
    ("Brokers-InstutionalInvestors-Foreign&MainlandAreaInstitutionalInvestors", "外資及陸資"),
    ("Brokers-InstutionalInvestors-ManagedFuturesEnterprisesAndFuturesTrustFunds", "期貨經理及信託基金"),
    ("Brokers-InstutionalInvestors-OtherInstitutionalInvesters", "其他機構投資人"),
)


@dataclass(frozen=True)
class OptionDelta:
    contract: str
    side: str                       # 買權 / 賣權
    month: str                      # "202701", weekly "202701W1"
    strike: Optional[Decimal]
    delta: Optional[Decimal]
    settlement_day: str             # YYYYMMDD


@dataclass(frozen=True)
class OpenInterestChange:
    """All stock-index options together (股價指數類選擇權)."""
    date: str                       # YYYYMMDD
    open_interest: Optional[int]
    previous_date: str
    previous_open_interest: Optional[int]
    change: Optional[int]


@dataclass(frozen=True)
class IndexMargin:
    date: str                       # YYYYMMDD
    product: str                    # "臺股期貨"
    clearing: Optional[Decimal]     # 元
    maintenance: Optional[Decimal]
    initial: Optional[Decimal]


@dataclass(frozen=True)
class StockFuturesMargin:
    date: str                       # YYYYMMDD
    contract: str                   # "CAF"
    stock_code: str
    name: str                       # "南亞期貨"
    group: str                      # "級距3"
    clearing_rate: str              # as published: "15.00%"
    maintenance_rate: str
    initial_rate: str


@dataclass(frozen=True)
class AnnualVolume:
    year: str                       # 西元
    contract: str
    name: str
    volume: Optional[int]
    trading_days: Optional[int]
    daily_average: Optional[int]


@dataclass(frozen=True)
class InvestorVolume:
    investor: str                   # a label of INVESTORS
    buy: Optional[int]
    sell: Optional[int]


@dataclass(frozen=True)
class MonthlyStatistics:
    month: str                      # YYYYMM
    product: str                    # "股價指數期貨"
    total: Optional[int]            # one side
    open_interest: Optional[int]    # at the end of the month
    investors: Tuple[InvestorVolume, ...]


@dataclass(frozen=True)
class StockFutures:
    contract: str                   # "CDF"
    stock_code: str
    stock_name: str


def _records(client: TWSEAPIClient, endpoint: str, fields: Sequence[str],
             ttl: float = LATEST_DAY_CACHE_TTL) -> List[Dict[str, Any]]:
    reply = client.fetch_json(f"{BASE_URL}/{endpoint}", headers=TAIFEX_HEADERS, cache_ttl=ttl)
    return json_records(reply, fields, f"TAIFEX openapi {endpoint}")


def _text(r: Dict[str, Any], field: str) -> str:
    return str(r[field]).strip()


def option_deltas(client: TWSEAPIClient) -> List[OptionDelta]:
    """Every option series' delta (~8,200)."""
    rows = _records(client, "DailyOptionsDelta", (
        "Contract", "CallPut", "ContractMonth(Week)", "StrikePrice", "Delta", "ContractSettlementDay"))
    return [OptionDelta(
        contract=_text(r, "Contract"), side=_text(r, "CallPut"), month=_text(r, "ContractMonth(Week)"),
        strike=decimal_or_none(r["StrikePrice"]), delta=decimal_or_none(r["Delta"]),
        settlement_day=_text(r, "ContractSettlementDay"),
    ) for r in rows]


def index_options_oi_change(client: TWSEAPIClient) -> Optional[OpenInterestChange]:
    """The stock-index options' open interest today and the trading day before, or None without data."""
    rows = _records(client, "va01", ("Date", "OpenInterest", "PreviousDay", "PreviousDayOpenInterest", "Change"))
    if not rows:
        return None
    r = rows[0]
    return OpenInterestChange(
        date=_text(r, "Date"), open_interest=int_or_none(r["OpenInterest"]), previous_date=_text(r, "PreviousDay"),
        previous_open_interest=int_or_none(r["PreviousDayOpenInterest"]), change=int_or_none(r["Change"]))


def index_margins(client: TWSEAPIClient) -> List[IndexMargin]:
    """The margin each stock-index futures and options product requires."""
    rows = _records(client, "IndexFuturesAndOptionsMargining", (
        "Date", "Contract", "ClearingMargin", "MaintenanceMargin", "InitialMargin"))
    return [IndexMargin(
        date=_text(r, "Date"), product=_text(r, "Contract"), clearing=decimal_or_none(r["ClearingMargin"]),
        maintenance=decimal_or_none(r["MaintenanceMargin"]), initial=decimal_or_none(r["InitialMargin"]),
    ) for r in rows]


def stock_futures_margins(client: TWSEAPIClient) -> List[StockFuturesMargin]:
    """The margin rate of every stock futures contract."""
    rows = _records(client, "SingleStockFuturesMargining", (
        "Date", "Contract", "UnderlyingSecurityCode", "ContractName", "GroupLevel", "ClearingMarginRate",
        "MaintenanceMarginRate", "InitialMarginRate"))
    return [StockFuturesMargin(
        date=_text(r, "Date"), contract=_text(r, "Contract"), stock_code=_text(r, "UnderlyingSecurityCode"),
        name=_text(r, "ContractName"), group=_text(r, "GroupLevel"), clearing_rate=_text(r, "ClearingMarginRate"),
        maintenance_rate=_text(r, "MaintenanceMarginRate"), initial_rate=_text(r, "InitialMarginRate"),
    ) for r in rows]


def annual_volumes(client: TWSEAPIClient) -> List[AnnualVolume]:
    """Every futures product's trading volume in each year since 1998."""
    rows = _records(client, "AnnualTradingVolume", (
        "YYYY", "Contract", "ContractName", "Volume", "NumberOfTradingDays", "AvgDailyTradingVolume"))
    return [AnnualVolume(
        year=_text(r, "YYYY"), contract=_text(r, "Contract"), name=_text(r, "ContractName"),
        volume=int_or_none(r["Volume"]), trading_days=int_or_none(r["NumberOfTradingDays"]),
        daily_average=int_or_none(r["AvgDailyTradingVolume"]),
    ) for r in rows]


def monthly_statistics(client: TWSEAPIClient, market: Market) -> List[MonthlyStatistics]:
    """Last month's trading of each futures or options product class, by investor group."""
    rows = _records(client, MONTHLY_STATISTICS[market], (
        "YYYYMM", "ContactName", "TotalVolume", "MonthEndOpenInterest",
        *(f"{column}({side})" for column, _label in INVESTORS for side in ("Buy", "Sell"))))
    return [MonthlyStatistics(
        month=_text(r, "YYYYMM"), product=_text(r, "ContactName"), total=int_or_none(r["TotalVolume"]),
        open_interest=int_or_none(r["MonthEndOpenInterest"]),
        investors=tuple(InvestorVolume(label, int_or_none(r[f"{column}(Buy)"]), int_or_none(r[f"{column}(Sell)"]))
                        for column, label in INVESTORS),
    ) for r in rows]


def stock_futures(client: TWSEAPIClient, stock_code: str) -> List[StockFutures]:
    """Every stock futures contract on ``stock_code`` (a stock may have a standard and a mini one)."""
    rows = _records(client, "SSFLists", ("Contract", "StockCode", "StockName"), ttl=SSF_LISTS_CACHE_TTL)
    return [StockFutures(contract=_text(r, "Contract"), stock_code=stock_code, stock_name=_text(r, "StockName"))
            for r in rows if _text(r, "StockCode") == stock_code]
