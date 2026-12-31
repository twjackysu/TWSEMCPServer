"""Data formatting utilities."""

from decimal import Decimal
from typing import Any, Callable, List, Optional, Sequence, TypeVar, Union
from .constants import (
    MSG_NO_DATA,
    MSG_NO_DATA_FOR_CODE,
    MSG_TOTAL_RECORDS,
    MSG_NO_MATCHING_DATA,
    DEFAULT_DISPLAY_LIMIT,
)
from .pagination import Page
from .types import DataFormatter, TWSEDataItem

T = TypeVar("T")

def format_properties_with_values_multiline(data: TWSEDataItem) -> str:
    """
    Format dictionary properties as multiline string.
    
    Args:
        data: Dictionary with key-value pairs to format
        
    Returns:
        Formatted string with each property on a new line
    """
    if not data:
        return ""
    
    description_items = [f"{key}: {value}" for key, value in data.items()]
    return "\n".join(description_items)

def format_multiple_records(records: List[TWSEDataItem], separator: str = "-" * 30) -> str:
    """
    Format multiple records as a single string with separators.
    
    Args:
        records: List of dictionary records to format
        separator: String to separate records
        
    Returns:
        Formatted string with all records separated by separator
    """
    if not records:
        return ""
    
    formatted_items = []
    for record in records:
        if isinstance(record, dict):
            formatted_item = format_properties_with_values_multiline(record)
            formatted_items.append(formatted_item)
            formatted_items.append(separator)
    
    return "\n".join(formatted_items)

def format_records_or_no_data(records: List[TWSEDataItem], data_type: str) -> str:
    """``format_multiple_records``, or MSG_NO_DATA when the source has none (never an empty reply)."""
    return format_multiple_records(records) if records else MSG_NO_DATA.format(data_type=data_type)


def format_record_or_no_data(record: Optional[TWSEDataItem], code: str, data_type: str) -> str:
    """Every field of ``code``'s row, or MSG_NO_DATA_FOR_CODE when the source has no row for it."""
    if not record:
        return MSG_NO_DATA_FOR_CODE.format(query_target=f"代號 {code} ", data_type=data_type)
    return format_properties_with_values_multiline(record)


def is_empty_or_na(value: str | None) -> bool:
    """
    Check if a value is considered empty or N/A.
    
    Args:
        value: Value to check
        
    Returns:
        True if value is "0", "0.000", "N/A", empty string, or None
    """
    return value in ["0.000", "0", "N/A", "", None]

def has_meaningful_data(item: TWSEDataItem, fields: Union[str, Sequence[str]]) -> bool:
    """
    Check if any of the specified fields has meaningful (non-empty, non-N/A) data.

    Args:
        item: Dictionary to check
        fields: Single field name or list of field names to check

    Returns:
        True if ANY field has meaningful data (not "0", "N/A", etc.)
    """
    if isinstance(fields, str):
        fields = [fields]

    return any(
        not is_empty_or_na(item.get(field))
        for field in fields
    )

def filter_meaningful_fields(item: TWSEDataItem, exclude_fields: Union[str, Sequence[str], None] = None) -> TWSEDataItem:
    """
    Filter a dictionary to only include fields with meaningful values.

    Args:
        item: Dictionary to filter
        exclude_fields: Field names to exclude from output (even if they have meaningful values)

    Returns:
        New dictionary with only meaningful fields
    """
    if exclude_fields is None:
        exclude_fields = []
    elif isinstance(exclude_fields, str):
        exclude_fields = [exclude_fields]

    result = {}
    for field, value in item.items():
        if field not in exclude_fields and not is_empty_or_na(value):
            result[field] = value

    return result

def format_meaningful_fields_only(item: TWSEDataItem, exclude_fields: Union[str, Sequence[str], None] = None) -> str:
    """
    Format only fields with meaningful values as a multiline string.

    Args:
        item: Dictionary to format
        exclude_fields: Field names to exclude from output

    Returns:
        Formatted string with only meaningful fields
    """
    meaningful_data = filter_meaningful_fields(item, exclude_fields)
    return format_properties_with_values_multiline(meaningful_data)


def format_titled_list(
    rows: Sequence[T],
    title: str,
    line: Callable[[T], str],
    limit: int = DEFAULT_DISPLAY_LIMIT,
    offset: int = 0,
    *,
    data_type: str = "",
    note: str = "",
    unit: str = "筆",
    preface: str = "",
) -> str:
    """One page of ``rows`` under a 【title】, one ``line(row)`` each.

    "【title】（共 N 筆，note，顯示第 a–b 筆）", a blank line, the lines, and "... 還有 N 筆，使用 offset=X
    查看更多" when more follow. ``data_type`` (default: ``title``) names the data in the reply for an offset past the
    last row; ``preface`` goes between the title and the rows. Say "查無…" before calling this when there are no rows.
    """
    paged = Page(limit, offset).take(rows)
    if paged.past_end:
        return paged.out_of_range(data_type or title)
    about = "，".join(part for part in (f"共 {paged.total} {unit}", note, paged.span(unit)) if part)
    lines = [f"【{title}】（{about}）\n", *([preface] if preface else []), *(line(row) for row in paged.rows)]
    if paged.more(unit):
        lines.append("\n" + paged.more(unit))
    return "\n".join(lines)


def format_list_response(
    data: Sequence[T],
    data_type: str,
    formatter: Callable[[T], str] | None = None,
    limit: int = DEFAULT_DISPLAY_LIMIT,
    offset: int = 0,
) -> str:
    """
    Format a list of records with standard header and pagination.

    Args:
        data: List of data records (already filtered if applicable): OpenAPI dicts, gateway
            dataclasses or rows, whatever ``formatter`` takes
        data_type: Description of data type for header
        formatter: Optional custom formatter function for each item (default: every field of a dict)
        limit: Maximum number of items to display (default 50)
        offset: Number of records to skip from the start (default 0)

    Returns:
        Formatted string with header, items, and pagination info, MSG_NO_MATCHING_DATA
        when there is nothing to show, or MSG_OFFSET_OUT_OF_RANGE when offset is past
        the last record
    """
    if not data:
        # 呼叫端多半在抓完資料後才做 name 關鍵字或有效欄位過濾，過濾到一筆不剩時就會走到
        # 這裡。回空字串等於讓工具回覆一片空白，呼叫端無從分辨是「查無符合的資料」還是
        # 工具壞掉，所以這裡必須自己講清楚。
        return MSG_NO_MATCHING_DATA.format(data_type=data_type)

    paged = Page(limit, offset).take(data)
    if paged.past_end:
        # offset 已經翻過最後一筆：照常組表頭會印出「（顯示第 101–2 筆）」這種不可能的區間後接
        # 零列資料，呼叫端無從分辨是自己翻過頭還是工具壞掉。
        return paged.out_of_range(data_type)

    header = MSG_TOTAL_RECORDS.format(count=paged.total, data_type=data_type)
    if paged.span():
        header += f"（{paged.span()}）"
    result = header + "\n\n"

    if formatter is None:
        def default_formatter(item: Any) -> str:
            return f"- {format_properties_with_values_multiline(item)}\n"
        formatter = default_formatter

    result += "".join(formatter(item) for item in paged.rows)
    if paged.more():
        result += "\n" + paged.more()
    return result


def printed(value, blank: str = "--") -> str:
    """A gateway number as the exchanges print it: thousands separators, the published decimals.

    31855287 → "31,855,287"; Decimal("2440.00") → "2,440.00"; None → ``blank``.
    """
    return blank if value is None else f"{value:,}"


def plain(value, blank: str = "-") -> str:
    """A gateway number as sources print it without separators (TAIFEX CSVs): every published decimal kept.

    Decimal("83863.0") → "83863.0"; Decimal("0.00000000") → "0.00000000" (``str()`` would give "0E-8");
    62488 → "62488"; None → ``blank``.
    """
    if value is None:
        return blank
    return f"{value:f}" if isinstance(value, Decimal) else str(value)


def fixed(value: Optional[float], digits: int = 2, *, signed: bool = False, suffix: str = "") -> str:
    """A number we worked out ourselves, rounded: thousands separators, ``digits`` decimals, "-" for None.

    1234.567 → "1,234.57"; signed: 0.5 → "+0.50"; suffix "%": 3.2 → "3.20%".
    """
    return "-" if value is None else f"{value:{'+' if signed else ''},.{digits}f}{suffix}"


def truncate(text: str, n: int = 100) -> str:
    """Return text, appending '...' when longer than n chars."""
    return f"{text[:n]}..." if len(text) > n else text


def create_simple_list_formatter(
    name_field: str = "名稱",
    code_field: str = "代號", 
    *extra_fields: str
) -> DataFormatter:
    """
    Create a simple formatter for list items with name, code, and optional extra fields.
    
    Args:
        name_field: Field name for the item name
        code_field: Field name for the item code
        *extra_fields: Additional field names to include
        
    Returns:
        Formatter function that formats a single item
        
    Example:
        >>> formatter = create_simple_list_formatter("券商名稱", "券商代號", "總人數")
        >>> formatter({"券商名稱": "ABC", "券商代號": "001", "總人數": "100"})
        '- ABC (001): 總人數 100\\n'
    """
    def formatter(item: TWSEDataItem) -> str:
        name = item.get(name_field, "N/A")
        code = item.get(code_field, "N/A")
        
        # Build the result starting with name and code
        result = f"- {name} ({code})"
        
        # Add extra fields if provided
        if extra_fields:
            extras = []
            for field in extra_fields:
                value = item.get(field, "N/A")
                extras.append(f"{field} {value}")
            result += ": " + ", ".join(extras)
        
        return result + "\n"
    
    return formatter

def cap_rows(rows: List[Any], limit: int, hint: str = "請縮小查詢範圍") -> tuple[List[Any], str]:
    """Cap ``rows`` at ``limit`` and return the kept rows plus a header note.

    For row-oriented (list-of-list) sources that have no server-side paging —
    TAIFEX's CSV downloads, TWSE's legacy `tables` payloads — where dumping every
    row would produce a multi-megabyte string. The note is empty when nothing was
    dropped, so callers can append it unconditionally.
    """
    if len(rows) <= limit:
        return rows, ""
    return rows[:limit], f"，僅顯示前 {limit} 筆（{hint}）"
