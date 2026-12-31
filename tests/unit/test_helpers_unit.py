"""tests/helpers.py 判斷式的單元測試（不打網路）。

_skip_if_transient 與 records_or_skip 決定「該 skip 還是該讓測試紅」，判錯任一邊
都有代價：太寬鬆會把真正的 schema 破壞藏起來，太嚴格則 CI 會因上游暫時性狀況
（openapi.taifex.com.tw 的 CSV 區間、連假後的空資料）隨機變紅。
"""

import json

import pytest
import requests

from tests.helpers import _is_csv, _skip_if_transient, records_or_skip
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline

CSV_BODY = "日期,賣權成交量,買權成交量\n20260827,158174,129911\n"


@pytest.mark.parametrize("body", [CSV_BODY, "﻿" + CSV_BODY])
def test_detects_csv_with_and_without_bom(body):
    assert _is_csv(body)


@pytest.mark.parametrize("body", ['[{"Date": "20260827"}]', '{"stat": "OK"}', "  ", "<html><body>維護中, 請稍候</body></html>"])
def test_json_empty_and_html_bodies_are_not_csv(body):
    assert not _is_csv(body)


def _raised_inside(error, **kwargs):
    with _skip_if_transient("probe", **kwargs):
        raise error


def _http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(response=response)


@pytest.mark.parametrize("error, options", [
    (_http_error(503), {}), (requests.ConnectionError("down"), {}), (requests.exceptions.ChunkedEncodingError("cut"), {}),
    (json.JSONDecodeError("empty", "  ", 0), {}), (json.JSONDecodeError("csv", CSV_BODY, 0), {"taifex_openapi": True}),
])
def test_transient_failures_skip(error, options):
    with pytest.raises(pytest.skip.Exception):
        _raised_inside(error, **options)


@pytest.mark.parametrize("error, options", [
    (_http_error(404), {}), (UpstreamFormatError("欄位已變更"), {}),
    (json.JSONDecodeError("csv", CSV_BODY, 0), {}),  # TWSE 回 CSV 是真的格式變更（issue #58），不得比照期交所辦理
    (json.JSONDecodeError("html", "<html>維護中</html>", 0), {"taifex_openapi": True}),
])
def test_interface_changes_fail(error, options):
    with pytest.raises(type(error)):
        _raised_inside(error, **options)


def test_records_or_skip_returns_records():
    data = [{"Date": "20260929"}]
    assert records_or_skip(data, "probe") is data


def test_records_or_skip_skips_empty_list():
    """上游今天沒資料（如連假後的 t187ap42_L）不是 interface 變更，應 skip."""
    with pytest.raises(pytest.skip.Exception):
        records_or_skip([], "probe")


@pytest.mark.parametrize("data", [{"stat": "OK"}, None, "日期,成交量"])
def test_records_or_skip_fails_when_not_a_list(data):
    """回傳型別變了才是 interface 變更，必須 fail 而非 skip."""
    with pytest.raises(AssertionError):
        records_or_skip(data, "probe")
