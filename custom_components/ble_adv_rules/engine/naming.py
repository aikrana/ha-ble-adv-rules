"""Small naming and coercion helpers."""
from __future__ import annotations

import math
import re
import unicodedata

_TRUE_WORDS = frozenset({"true", "yes", "on", "1", "enable"})


def event_type_slug(title: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")
    return slug or "event"


def _finite_nonzero(number: float) -> bool:
    return math.isfinite(number) and number != 0


def coerce_bool(value: object) -> bool:
    """Truthiness of a rendered condition: true words, or any finite non-zero number."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, float):
        return _finite_nonzero(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _TRUE_WORDS:
            return True
        try:
            return _finite_nonzero(float(text))
        except (ValueError, OverflowError):
            return False
    return False
