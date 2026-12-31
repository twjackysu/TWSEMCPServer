"""One code's rows, or one page, of a list reply, read without parsing the rest of the list.

A list reply is one JSON array of flat objects. Most hold a thousand companies, but the list of every warrant is
44,717 rows in 48 MB: parsing all of it took 0.27 s and 144 MB for every code looked up, although the reply itself came
from the cache. ``CodeIndex`` goes through the bytes once (0.4 s, 13 MB) and remembers where the rows are, all of them
(``all``) and each code's (``rows``).
"""

import html
import json
import re
import unicodedata
from collections.abc import Sequence
from typing import Any, overload

from .errors import UpstreamFormatError

# An object without nested ones: strings (which may hold braces and escapes) and what stands between them.
# Possessive (*+): a body cut off in the middle fails at once instead of backtracking through megabytes.
_ROW = re.compile(rb'\{[^{}"]*+(?:"[^"\\]*+(?:\\.[^"\\]*+)*+"[^{}"]*+)*+\}', re.DOTALL)


_ENTITY = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|\w+);")  # with the semicolon: "?a=1&para=2" is a URL, not a "¶"


def _character(entity: re.Match[str]) -> str:
    # NFKC: some of them name a look-alike of the character meant (U+F963 for 北, U+2F24 for 大)
    return unicodedata.normalize("NFKC", html.unescape(entity[0]))


def decode_entities(row: dict[str, Any]) -> dict[str, Any]:
    """``row`` with the characters TWSE's lists publish as HTML entities ("&#21843;碁" for 啓碁), which neither a reader nor
    a search by name would recognize."""
    return {field: _ENTITY.sub(_character, value) if isinstance(value, str) and "&" in value else value
            for field, value in row.items()}


class ListRows(Sequence[dict[str, Any]]):
    """Rows of ``body`` at ``spans``, each parsed when it is read: a page of a long list costs its own rows only."""

    def __init__(self, body: bytes, spans: Sequence[tuple[int, int]]):
        self._body = body
        self._spans = spans

    def __len__(self) -> int:
        return len(self._spans)

    @overload
    def __getitem__(self, index: int) -> dict[str, Any]: ...
    @overload
    def __getitem__(self, index: slice) -> list[dict[str, Any]]: ...
    def __getitem__(self, index: int | slice) -> dict[str, Any] | list[dict[str, Any]]:
        if isinstance(index, slice):
            return [self._row(*span) for span in self._spans[index]]
        return self._row(*self._spans[index])

    def _row(self, start: int, end: int) -> dict[str, Any]:
        return decode_entities(json.loads(self._body[start:end]))


class CodeIndex:
    """Where the rows of each code are in ``body``, a list whose rows publish their code in one of ``fields``.

    Raises ``UpstreamFormatError`` when ``body`` is not a list of flat objects or its first row has none of ``fields``.
    """

    def __init__(self, body: bytes, fields: Sequence[str]):
        self._body = body
        self._spans: dict[str, list[tuple[int, int]]] = {}
        # "Code": "2330" — a quote inside a string value is escaped, so this cannot match in one.
        code = re.compile(rf'"(?:{"|".join(fields)})"\s*+:\s*+"([^"\\]*+)"'.encode())
        spans: list[tuple[int, int]] = []
        self.all = ListRows(body, spans)
        end = 0
        for row in _ROW.finditer(body):
            self._check_gap(end, row.start(), b"," if end else b"[")
            span = row.span()
            spans.append(span)
            published = code.search(body, *span)
            if published:
                self._spans.setdefault(published[1].decode(), []).append(span)
            elif not end:
                raise UpstreamFormatError(f"找不到代號欄位（{'、'.join(fields)}）：{self._text(row.start())}")
            end = row.end()
        self._check_gap(end, len(body), b"]" if end else b"[]")

    def rows(self, code: str) -> list[dict[str, Any]]:
        """Every row of ``code``, in the list's order."""
        return ListRows(self._body, self._spans.get(code, ()))[:]

    def _check_gap(self, start: int, end: int, expected: bytes) -> None:
        """Between two rows, and around them, there is nothing but the list's own punctuation."""
        if b"".join(self._body[start:end].split()) != expected:
            raise UpstreamFormatError(f"回應不是資料列清單：{self._text(start)}")

    def _text(self, start: int) -> str:
        return self._body[start:start + 300].decode("utf-8", errors="replace")
