"""One code's rows of a list reply, read without parsing the rest of the list.

A list reply is one JSON array of flat objects. Most hold a thousand companies, but the list of every warrant is
44,717 rows in 48 MB: parsing all of it took 0.27 s and 144 MB for every code looked up, although the reply itself came
from the cache. ``CodeIndex`` goes through the bytes once (0.4 s, 13 MB) and remembers where the rows of each code are.
"""

import json
import re
from collections.abc import Sequence
from typing import Any

from .errors import UpstreamFormatError

# An object without nested ones: strings (which may hold braces and escapes) and what stands between them.
# Possessive (*+): a body cut off in the middle fails at once instead of backtracking through megabytes.
_ROW = re.compile(rb'\{[^{}"]*+(?:"[^"\\]*+(?:\\.[^"\\]*+)*+"[^{}"]*+)*+\}', re.DOTALL)


class CodeIndex:
    """Where the rows of each code are in ``body``, a list whose rows publish their code in one of ``fields``.

    Raises ``UpstreamFormatError`` when ``body`` is not a list of flat objects or its first row has none of ``fields``.
    """

    def __init__(self, body: bytes, fields: Sequence[str]):
        self._body = body
        self._spans: dict[str, list[tuple[int, int]]] = {}
        # "Code": "2330" — a quote inside a string value is escaped, so this cannot match in one.
        code = re.compile(rf'"(?:{"|".join(fields)})"\s*+:\s*+"([^"\\]*+)"'.encode())
        end = 0
        for row in _ROW.finditer(body):
            self._check_gap(end, row.start(), b"," if end else b"[")
            published = code.search(body, *row.span())
            if published:
                self._spans.setdefault(published[1].decode(), []).append(row.span())
            elif not end:
                raise UpstreamFormatError(f"找不到代號欄位（{'、'.join(fields)}）：{self._text(row.start())}")
            end = row.end()
        self._check_gap(end, len(body), b"]" if end else b"[]")

    def rows(self, code: str) -> list[dict[str, Any]]:
        """Every row of ``code``, in the list's order."""
        return [json.loads(self._body[start:end]) for start, end in self._spans.get(code, ())]

    def _check_gap(self, start: int, end: int, expected: bytes) -> None:
        """Between two rows, and around them, there is nothing but the list's own punctuation."""
        if b"".join(self._body[start:end].split()) != expected:
            raise UpstreamFormatError(f"回應不是資料列清單：{self._text(start)}")

    def _text(self, start: int) -> str:
        return self._body[start:start + 300].decode("utf-8", errors="replace")
