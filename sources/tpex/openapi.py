"""TPEx OpenAPI (``https://www.tpex.org.tw/openapi/v1/<endpoint>``): the endpoints that serve the latest day only and have
no counterpart on the website, or a wider one (see ``tools/otc/daily_close.py``).

Every reply is a list of objects with English names and string values, no parameters::

    tpex_mainboard_daily_close_quotes  [{"Date": "1151230", "SecuritiesCompanyCode": "00411A", "CompanyName": "主動統一前沿科技",
                                         "Close": "9.88", "Change": "-0.01 ", "Open": "9.88", …, "Average": "9.84",
                                         "TradingShares": "3543663", "TransactionAmount": "34869083", …}, …]
    tpex_index                         [{"Date": "20261201", "Open": "305.59", …, "Close": "317.46", "Change": "14.37"}, …]
    tpex_odd_stock                     [{"Date": "1151231", …, "TradeVolume": "3382", "NumberOfTransactions": "15",
                                         "TradeAmount": "33780", "Price": "9.99", "LastBestBidPrice": "9.98", …}, …]
    tpex_trading_warning_information   [{"Date": "1151230", …, "TradingInformation": "最近六個營業日…", "ClosePrice": "87.80",
                                         "PriceEarningRatio": "21.41"}, …]
    tpex_disposal_information          [{"Date": "1151230", …, "DispositionPeriod": "1151231~1160107",
                                         "DispositionReasons": "連續3個營業日", "DisposalCondition": "* 公布日期：…"}, …]
    mopsfin_t187ap03_O                 [{"Date": "1151231", "SecuritiesCompanyCode": "1240", "SecuritiesIndustryCode": "33", …}, …]

Dates are ROC (1151230) except tpex_index's. Prices without a trade are "---", a missing P/E is "N/A". The daily quotes
hold every security (~13,900 rows, 5.4 MB, mostly warrants); tpex_index covers the current month; mopsfin_t187ap03_O is
every OTC company's profile, its industry codes the same two digits as TWSE's 產業別.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from collections.abc import Sequence

from utils.api_client import TWSEAPIClient
from utils.parse import decimal_or_none, int_or_none

from ..caching import LATEST_DAY_CACHE_TTL
from ..replies import json_records

BASE_URL = "https://www.tpex.org.tw/openapi/v1"


@dataclass(frozen=True)
class OtcClose:
    date: str                   # ROC, as published ("1151230")
    code: str
    name: str
    close: Decimal | None    # None when there was no trade ("---"); likewise the other prices
    change: str                 # as published: "+0.23", "-0.01", "---"
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    average: Decimal | None
    volume: int | None       # TradingShares, 定價 trades included
    value: int | None        # TransactionAmount (NT$)
    transactions: int | None


@dataclass(frozen=True)
class OtcIndexDay:
    date: str                   # YYYYMMDD
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    change: Decimal | None


@dataclass(frozen=True)
class OtcOddLot:
    date: str                   # ROC, as published
    code: str
    name: str
    price: Decimal | None
    volume: int | None       # TradeVolume (shares)
    value: int | None        # TradeAmount (NT$)
    bid: Decimal | None      # LastBestBidPrice
    bid_volume: int | None
    ask: Decimal | None      # LastBestAskPrice
    ask_volume: int | None


@dataclass(frozen=True)
class OtcWarning:
    date: str                   # ROC, as published
    code: str
    name: str
    reason: str                 # TradingInformation
    close: Decimal | None
    pe: Decimal | None       # None for "N/A" (a loss)


@dataclass(frozen=True)
class OtcDisposal:
    date: str                   # ROC, as published
    code: str
    name: str
    period: str                 # "1151231~1160107"
    reason: str
    condition: str              # the whole announcement (several hundred characters)


def _records(client: TWSEAPIClient, endpoint: str, fields: Sequence[str]) -> list[dict[str, Any]]:
    reply = client.fetch_json(f"{BASE_URL}/{endpoint}", cache_ttl=LATEST_DAY_CACHE_TTL)
    return json_records(reply, ("Date", *fields), f"TPEx openapi {endpoint}")


def _security(r: dict[str, Any]) -> dict[str, str]:
    return {"date": str(r["Date"]).strip(), "code": str(r["SecuritiesCompanyCode"]).strip(),
            "name": str(r["CompanyName"]).strip()}


def otc_daily_closes(client: TWSEAPIClient) -> list[OtcClose]:
    """Every OTC security's quotes on the latest trading day, warrants included."""
    rows = _records(client, "tpex_mainboard_daily_close_quotes", (
        "SecuritiesCompanyCode", "CompanyName", "Close", "Change", "Open", "High", "Low", "Average", "TradingShares",
        "TransactionAmount", "TransactionNumber"))
    return [OtcClose(
        **_security(r),
        close=decimal_or_none(r["Close"]), change=str(r["Change"]).strip(), open=decimal_or_none(r["Open"]),
        high=decimal_or_none(r["High"]), low=decimal_or_none(r["Low"]), average=decimal_or_none(r["Average"]),
        volume=int_or_none(r["TradingShares"]), value=int_or_none(r["TransactionAmount"]),
        transactions=int_or_none(r["TransactionNumber"]),
    ) for r in rows]


def otc_index_days(client: TWSEAPIClient) -> list[OtcIndexDay]:
    """The OTC index's open, high, low and close for each trading day of the current month, oldest first."""
    rows = _records(client, "tpex_index", ("Open", "High", "Low", "Close", "Change"))
    return [OtcIndexDay(
        date=str(r["Date"]).strip(), open=decimal_or_none(r["Open"]), high=decimal_or_none(r["High"]),
        low=decimal_or_none(r["Low"]), close=decimal_or_none(r["Close"]), change=decimal_or_none(r["Change"]),
    ) for r in rows]


def otc_odd_lots(client: TWSEAPIClient) -> list[OtcOddLot]:
    """Every OTC security's odd-lot (零股) trading on the latest trading day."""
    rows = _records(client, "tpex_odd_stock", (
        "SecuritiesCompanyCode", "CompanyName", "Price", "TradeVolume", "TradeAmount", "LastBestBidPrice",
        "LastBestBidVolume", "LastBestAskPrice", "LastBestAskVolume"))
    return [OtcOddLot(
        **_security(r),
        price=decimal_or_none(r["Price"]), volume=int_or_none(r["TradeVolume"]), value=int_or_none(r["TradeAmount"]),
        bid=decimal_or_none(r["LastBestBidPrice"]), bid_volume=int_or_none(r["LastBestBidVolume"]),
        ask=decimal_or_none(r["LastBestAskPrice"]), ask_volume=int_or_none(r["LastBestAskVolume"]),
    ) for r in rows]


def otc_warnings(client: TWSEAPIClient) -> list[OtcWarning]:
    """The OTC securities TPEx currently lists as 注意股票, with the reason."""
    rows = _records(client, "tpex_trading_warning_information", (
        "SecuritiesCompanyCode", "CompanyName", "TradingInformation", "ClosePrice", "PriceEarningRatio"))
    return [OtcWarning(
        **_security(r), reason=str(r["TradingInformation"]).strip(), close=decimal_or_none(r["ClosePrice"]),
        pe=decimal_or_none(r["PriceEarningRatio"]),
    ) for r in rows]


def otc_disposals(client: TWSEAPIClient) -> list[OtcDisposal]:
    """The OTC securities currently under disposal (處置股票), with the period, reason and measures."""
    rows = _records(client, "tpex_disposal_information", (
        "SecuritiesCompanyCode", "CompanyName", "DispositionPeriod", "DispositionReasons", "DisposalCondition"))
    return [OtcDisposal(
        **_security(r), period=str(r["DispositionPeriod"]).strip(), reason=str(r["DispositionReasons"]).strip(),
        condition=str(r["DisposalCondition"]).strip(),
    ) for r in rows]


def otc_industry_codes(client: TWSEAPIClient) -> dict[str, str]:
    """OTC company code → its two-digit industry code ("" for a company TPEx gives none)."""
    rows = _records(client, "mopsfin_t187ap03_O", ("SecuritiesCompanyCode", "SecuritiesIndustryCode"))
    return {str(r["SecuritiesCompanyCode"]).strip(): str(r["SecuritiesIndustryCode"]).strip() for r in rows}
