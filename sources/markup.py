"""HTML in what a source sends: the tags around a value in a cell (a colour, a link, a line break), which are never part of
it, and whole pages whose tables hold the data (the legacy MOPS site, the SITCA ETF zone)."""

import re
from html.parser import HTMLParser

_TAG_RE = re.compile(r"<[^>]+>")


def strip_tags(cell: object) -> str:
    """The text of a cell holding one value: "<p style= color:red>+</p>" → "+"."""
    return _TAG_RE.sub("", str(cell)).strip()


def cell_text(cell: object) -> str:
    """The text of a cell holding words: every tag and run of whitespace becomes one space ("元大<br>台灣50" → "元大 台灣50")."""
    return " ".join(_TAG_RE.sub(" ", str(cell)).replace("&nbsp;", " ").split())


class _TableParser(HTMLParser):
    """Collect the ``<tr>`` rows of a table as text cells.

    With ``table_id`` it reads the first ``<table>`` carrying that id; with ``None`` it reads
    every top-level table (legacy pages such as t35sc09 / t05st11 give their tables no id),
    appending each table's rows to ``tables``.
    """

    def __init__(self, table_id: str | None):
        super().__init__(convert_charrefs=True)
        self.table_id = table_id
        self.depth = 0  # nesting depth inside the target table; 0 = outside
        self.rows: list[list[str]] = []
        self.tables: list[list[list[str]]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._done = False

    def handle_starttag(self, tag, attrs):
        if self._done:
            return
        if tag == "table":
            if self.depth and self._cell is None:
                # A <table> outside any cell cannot be nested: the legacy pages start a new
                # table every few hundred rows without closing the previous one (t35sc09).
                self._close_table()
                if self._done:
                    return
            if self.depth:
                self.depth += 1
            elif self.table_id is None or dict(attrs).get("id") == self.table_id:
                self.depth = 1
                self.rows = []
            return
        if tag == "br" and self._cell is not None:
            self._cell.append(" ")
        # Rows/cells of a table nested inside a cell are folded into that cell's text.
        if self.depth != 1:
            return
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if not self.depth or self._done:
            return
        if tag == "table":
            self.depth -= 1
            if not self.depth:
                self.depth = 1  # _close_table expects to be inside the table
                self._close_table()
        elif self.depth != 1:
            return
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def _close_table(self):
        """Finish the table being read (depth 1) and record its rows."""
        if self._row:
            self.rows.append(self._row)
        self._row, self._cell = None, None
        self.depth = 0
        self.tables.append(self.rows)
        # With an id there is exactly one table to read; without, keep going.
        self._done = self.table_id is not None

    def handle_data(self, data):
        if self.depth and self._cell is not None:
            self._cell.append(data)


def parse_html_table(html: str, table_id: str) -> list[list[str]]:
    """Return the rows (header rows included) of ``<table id=table_id>`` as text cells."""
    parser = _TableParser(table_id)
    parser.feed(html)
    return parser.rows


def parse_html_tables(html: str) -> list[list[list[str]]]:
    """Return every top-level ``<table>`` in the page as a list of text-cell rows."""
    parser = _TableParser(None)
    parser.feed(html)
    return parser.tables
