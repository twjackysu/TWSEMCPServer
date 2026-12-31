"""sources/replies.py：gateway 共用的回應檢查（不打網路）。"""

import pytest

from sources.columns import field_names
from sources.replies import first_table, json_object, json_records, same_width
from utils.errors import UpstreamFormatError

pytestmark = pytest.mark.offline


def test_json_object():
    assert json_object({"stat": "OK"}, "X") == {"stat": "OK"}
    with pytest.raises(UpstreamFormatError, match="X 回應不是 JSON 物件"):
        json_object([], "X")


def test_first_table():
    assert first_table({"tables": [{"data": [1]}, {"data": [2]}]}, "X") == {"data": [1]}
    assert first_table({"tables": []}, "X") == {}  # 沒資料的日子
    for reply in ({"stat": "ok"}, [], {"tables": None}):
        with pytest.raises(UpstreamFormatError, match="X 回應不再有 tables"):
            first_table(reply, "X")


def test_same_width():
    assert list(same_width([["a", 1], ("b", 2)], ["名稱", "值"], "X")) == [["a", 1], ("b", 2)]
    for row in (["a"], ["a", 1, 2], None, "ab"):
        with pytest.raises(UpstreamFormatError, match="欄位有 2 個"):
            list(same_width([row], ["名稱", "值"], "X"))


def test_json_records():
    rows = [{"Date": "1", "Close": "2", "New": "3"}]
    assert json_records(rows, ("Date", "Close"), "X") == rows  # 上游多了欄位無妨
    assert json_records([], ("Date",), "X") == []
    with pytest.raises(UpstreamFormatError, match="Open"):
        json_records(rows, ("Date", "Open"), "X")
    for reply in ({"stat": "OK"}, "日期,收盤", [["1", "2"]]):
        with pytest.raises(UpstreamFormatError):
            json_records(reply, ("Date",), "X")


def test_field_names_are_stripped():
    assert field_names({"fields": [" 代號", "名稱 "]}) == ["代號", "名稱"] and field_names({}) == []
