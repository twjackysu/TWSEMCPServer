"""Tool field dependency tests.

Verifies that fields our tools explicitly access (via .get("field")) are still
present in live API responses.  Extra fields added by TWSE are ignored — only
missing required fields cause a failure, because that means a tool will silently
return "N/A" instead of real data.

To add a new endpoint: edit tests/contract/tool_field_dependencies.py.
"""

from importlib import import_module

import pytest

from tests.contract.tool_field_dependencies import TOOL_REQUIRED_FIELDS
from toolkit import CompanyToolSpec
from tools import discover_tool_modules
from utils import TWSEAPIClient
from utils.errors import UpstreamFormatError


@pytest.mark.parametrize("endpoint", sorted(TOOL_REQUIRED_FIELDS.keys()))
def test_tool_required_fields_present(endpoint):
    """All fields our tools hardcode must still exist in the live API response."""
    data = TWSEAPIClient.get_instance().fetch_data(endpoint)

    if not data:
        pytest.skip(f"API {endpoint} returned no data; cannot verify field presence")

    first_item = data[0]
    assert isinstance(first_item, dict), (
        f"API {endpoint} should return a list of dicts, got {type(first_item).__name__}"
    )

    required = TOOL_REQUIRED_FIELDS[endpoint]
    actual = set(first_item.keys())
    missing = [f for f in required if f not in actual]

    assert not missing, (
        f"API {endpoint} removed fields that our tools use.\n"
        f"Missing: {missing}\n"
        f"Actual fields now: {sorted(actual)}\n"
        f"Fix: update the tool's .get() calls to use the new field names, "
        f"then update tool_field_dependencies.py to match."
    )


def test_every_company_list_has_a_code_column():
    """The company tools find their rows by code. t187ap22_L and t187ap23_L publish it as 股票代號 where the other lists
    say 公司代號; filtered by the wrong name, their tools answered 查無 for every company."""
    endpoints = {spec.endpoint for module in map(import_module, discover_tool_modules()) for specs in vars(module).values()
                 if isinstance(specs, list) for spec in specs if isinstance(spec, CompanyToolSpec)}
    assert len(endpoints) > 30, f"找不到公司查詢工具的規格：{sorted(endpoints)}"
    changed = []
    for endpoint in sorted(endpoints):
        try:
            TWSEAPIClient.get_instance().fetch_company_data(endpoint, "2330")
        except UpstreamFormatError as e:
            changed.append(str(e))
    assert not changed, "\n".join(changed)
