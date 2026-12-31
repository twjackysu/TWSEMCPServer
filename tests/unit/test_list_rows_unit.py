"""utils/list_rows.py 與 fetch_company_data / fetch_data 的單元測試：依代號取列，不解析整份清單（不打網路）。"""

import json

import pytest

from tests.offline import OfflineClient
from utils.api_client import CODE_FIELDS
from utils.errors import UpstreamFormatError
from utils.list_rows import CodeIndex

pytestmark = pytest.mark.offline

ROWS = [
    {"公司代號": "2330", "公司名稱": "台積電", "說明": '含 "引號"、{大括號}、反斜線 \\ 與\n換行'},
    {"公司代號": "1101", "公司名稱": "台泥", "說明": '"公司代號": "2330"'},
    {"公司代號": "2330", "公司名稱": "台積電", "說明": ""},
    {"公司代號": "", "公司名稱": "合計", "說明": None},
]


@pytest.mark.parametrize("layout", [{}, {"indent": 2}, {"separators": (",", ":")}])
def test_rows_of_a_code_equal_a_full_parse(layout):
    index = CodeIndex(json.dumps(ROWS, ensure_ascii=False, **layout).encode(), CODE_FIELDS)
    for code in ("2330", "1101", "", "9999"):
        assert index.rows(code) == [r for r in ROWS if r["公司代號"] == code]


@pytest.mark.parametrize("field", CODE_FIELDS)
def test_every_code_column_is_found(field):
    assert CodeIndex(json.dumps([{"出表日期": "1151231", field: "2330"}], ensure_ascii=False).encode(), CODE_FIELDS).rows("2330")


def test_an_empty_list_has_no_rows():
    assert CodeIndex(b" [ ]\n", CODE_FIELDS).rows("2330") == []


BODY = json.dumps(ROWS, ensure_ascii=False).encode()


@pytest.mark.parametrize("body", [
    BODY[:-1], BODY[:-20], BODY[1:], BODY + b"x", BODY.replace(b"}, {", b"} {", 1), b"", b"{}", b"null", b"[1, 2]",
    b'[{"Code": {"a": 1}}]', b'[[{"Code": "1"}]]',
], ids=range(11))
def test_anything_but_a_list_of_flat_objects_is_a_format_error(body):
    with pytest.raises(UpstreamFormatError):
        CodeIndex(body, CODE_FIELDS)


def test_list_without_a_code_column_is_a_format_error_not_no_data():
    with pytest.raises(UpstreamFormatError, match="找不到代號欄位.*股票名稱"):
        OfflineClient({"/x": [{"股票名稱": "台積電"}]}).fetch_company_data("/x", "2330")


@pytest.mark.parametrize("read", [lambda c: c.fetch_data("/x"), lambda c: c.fetch_company_data("/x", "2330")])
def test_a_reply_that_is_not_a_list_is_a_format_error_and_is_asked_again(read):
    asked = []

    def route(_params, _body):
        asked.append(1)
        return {"message": "busy"} if len(asked) == 1 else [{"Code": "2330"}]

    client = OfflineClient({"/x": route})
    client.cache_ttl = 60
    with pytest.raises(UpstreamFormatError, match="不是資料列清單"):
        read(client)
    assert read(client) == read(client) == [{"Code": "2330"}] and len(asked) == 2


def test_lookups_of_several_codes_go_through_the_list_once(monkeypatch):
    built = []
    monkeypatch.setattr("utils.api_client.CodeIndex", lambda *args: built.append(1) or CodeIndex(*args))
    client = OfflineClient({"/x": ROWS})
    client.cache_ttl = 60
    assert [len(client.fetch_company_data("/x", code)) for code in ("2330", "1101", "9999", "2330")] == [2, 1, 0, 2]
    assert len(client.fetch_data("/x")) == 4 and built == [1]


def test_a_caller_cannot_change_what_the_next_one_gets():
    client = OfflineClient({"/x": ROWS})
    client.cache_ttl = 60
    client.fetch_company_data("/x", "1101")[0]["公司名稱"] = "改掉"
    assert client.fetch_company_data("/x", "1101")[0]["公司名稱"] == "台泥"
