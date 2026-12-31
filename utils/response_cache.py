"""An in-memory cache whose entries expire and whose total size is bounded.

``TWSEAPIClient`` keeps two: raw response bodies (``fetch_json`` / ``fetch_bytes`` calls that pass ``cache_ttl``)
and parsed OpenAPI lists (``fetch_data``). Bodies range from 1 KB to 5 MB, so a bound on the number of entries alone
says nothing about memory: 256 T86 or TPEx daily-close replies are over 1 GB. Expired entries are dropped whenever
something is stored, so a list read once does not stay for the life of the process.
"""

import threading
import time
from collections import OrderedDict
from typing import Generic, NamedTuple, TypeVar
from collections.abc import Callable

T = TypeVar("T")


class _Entry(NamedTuple):
    value: object
    stored_at: float
    expires_at: float
    size: int


class ExpiringCache(Generic[T]):
    """Thread-safe. ``max_entries`` / ``max_size`` None means no such bound; ``size_of`` measures one value."""

    def __init__(self, max_entries: int | None = None, max_size: int | None = None,
                 size_of: Callable[[T], int] = lambda value: 0):
        self.max_entries = max_entries
        self.max_size = max_size
        self._size_of = size_of
        self._lock = threading.Lock()
        self._entries: "OrderedDict[str, _Entry]" = OrderedDict()  # oldest first
        self._size = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def get(self, key: str, ttl: float) -> T | None:
        """The value stored under ``key`` less than ``ttl`` seconds ago, or None."""
        with self._lock:
            entry = self._entries.get(key)
        if entry is None or time.monotonic() - entry.stored_at >= ttl:
            return None
        return entry.value  # type: ignore[return-value]

    def put(self, key: str, value: T, ttl: float) -> None:
        """Store ``value`` for ``ttl`` seconds, dropping expired entries and then the oldest ones over a bound.

        A value larger than ``max_size`` by itself is not stored.
        """
        now, size = time.monotonic(), self._size_of(value)
        with self._lock:
            self._drop(key)
            for old in [k for k, e in self._entries.items() if e.expires_at <= now]:
                self._drop(old)
            if self.max_size is not None and size > self.max_size:
                return
            while self._entries and self._over(size):
                self._drop(next(iter(self._entries)))
            self._entries[key] = _Entry(value, now, now + ttl, size)
            self._size += size

    def _over(self, added: int) -> bool:
        return ((self.max_entries is not None and len(self._entries) >= self.max_entries)
                or (self.max_size is not None and self._size + added > self.max_size))

    def _drop(self, key: str) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            self._size -= entry.size
