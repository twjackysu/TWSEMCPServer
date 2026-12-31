"""HTML inside a cell: the tags some sources put around a value (a colour, a link, a line break) are never part of it."""

import re

_TAG_RE = re.compile(r"<[^>]+>")


def strip_tags(cell: object) -> str:
    """The text of a cell holding one value: "<p style= color:red>+</p>" → "+"."""
    return _TAG_RE.sub("", str(cell)).strip()


def cell_text(cell: object) -> str:
    """The text of a cell holding words: every tag and run of whitespace becomes one space ("元大<br>台灣50" → "元大 台灣50")."""
    return " ".join(_TAG_RE.sub(" ", str(cell)).replace("&nbsp;", " ").split())
