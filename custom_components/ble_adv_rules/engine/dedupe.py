"""Sliding-window duplicate suppression."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Hashable, Iterable


class Deduper:
    """Reject a signature seen again within `window` seconds of its last sighting."""

    def __init__(self, window: float, size: int = 16) -> None:
        self._window = window
        self._size = max(1, size)
        self._seen: OrderedDict[Hashable, float] = OrderedDict()

    def accept(self, signature: Hashable, now: float) -> bool:
        if self._window <= 0:
            return True
        last = self._seen.get(signature)
        duplicate = last is not None and now - last < self._window
        self._seen[signature] = now
        self._seen.move_to_end(signature)
        while len(self._seen) > self._size:
            self._seen.popitem(last=False)
        return not duplicate


class SignatureMap:
    """Small LRU map: advertisement signature -> ids of the sensors it fed."""

    def __init__(self, size: int = 16) -> None:
        self._size = max(1, size)
        self._items: OrderedDict[Hashable, frozenset[str]] = OrderedDict()

    def record(self, signature: Hashable, ids: Iterable[str]) -> None:
        self._items[signature] = frozenset(ids)
        self._items.move_to_end(signature)
        while len(self._items) > self._size:
            self._items.popitem(last=False)

    def lookup(self, signature: Hashable) -> frozenset[str]:
        found = self._items.get(signature)
        if found is None:
            return frozenset()
        self._items.move_to_end(signature)
        return found

    def __contains__(self, signature: Hashable) -> bool:
        """True when the signature was recorded (even for no sensors); LRU order untouched."""
        return signature in self._items
