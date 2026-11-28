"""Hex patterns with wildcard nibbles and optional masks."""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

MATCH_MODES = ("starts_with", "contains", "equals")

_SEPARATORS = re.compile(r"[\s:\-_]")
_PATTERN_CHARS = re.compile(r"[0-9a-f?]*")
_HEX_CHARS = re.compile(r"[0-9a-f]*")


class PatternError(ValueError):
    """Raised for a malformed pattern or mask."""


@dataclass(frozen=True)
class Pattern:
    values: bytes
    masks: bytes

    def __post_init__(self) -> None:
        if len(self.values) != len(self.masks):
            raise PatternError("values and masks must have the same length")

    def __len__(self) -> int:
        return len(self.values)


def _clean(text: str) -> str:
    return _SEPARATORS.sub("", text).lower()


def parse_pattern(text: str, mask: str | None = None) -> Pattern:
    """Parse hex text (``?`` = wildcard nibble) and an optional hex mask."""
    digits = _clean(text)
    if not _PATTERN_CHARS.fullmatch(digits):
        raise PatternError("invalid character in pattern")
    if len(digits) % 2:
        raise PatternError("odd number of digits in pattern")
    values = bytearray()
    masks = bytearray()
    for i in range(0, len(digits), 2):
        value = mask_byte = 0
        for char in digits[i:i + 2]:
            value <<= 4
            mask_byte <<= 4
            if char != "?":
                value |= int(char, 16)
                mask_byte |= 0xF
        values.append(value)
        masks.append(mask_byte)
    if mask is not None:
        mask_digits = _clean(mask)
        if not _HEX_CHARS.fullmatch(mask_digits):
            raise PatternError("invalid character in mask")
        if len(mask_digits) % 2:
            raise PatternError("odd number of digits in mask")
        if len(mask_digits) // 2 != len(masks):
            raise PatternError("mask length differs from pattern length")
        user = bytes.fromhex(mask_digits)
        masks = bytearray(m & u for m, u in zip(masks, user))
        values = bytearray(v & m for v, m in zip(values, masks))
    return Pattern(bytes(values), bytes(masks))


def _group(digits: str, size: int) -> str:
    return " ".join(digits[i:i + size] for i in range(0, len(digits), size))


def normalize_pattern_text(text: str) -> str:
    """Lower-case, strip separators, keep wildcards, group in 4-byte blocks."""
    return _group(_clean(text), 8)


def format_hex(data: bytes, group: int = 4) -> str:
    """Lower-case hex of ``data`` in groups of ``group`` bytes."""
    return _group(data.hex(), max(group, 1) * 2)


def _matches_at(pattern: Pattern, data: bytes, pos: int) -> bool:
    if pos < 0 or pos + len(pattern) > len(data):
        return False
    return all(
        (data[pos + i] & m) == v
        for i, (v, m) in enumerate(zip(pattern.values, pattern.masks))
    )


def pattern_matches(
    pattern: Pattern, data: bytes, mode: str = "starts_with", offset: int = 0
) -> bool:
    """Test ``data`` (from ``offset``) against ``pattern`` using ``mode``."""
    if mode not in MATCH_MODES:
        raise PatternError(f"unknown match mode: {mode}")
    if offset < 0 or offset > len(data):
        return False
    if mode == "starts_with":
        return _matches_at(pattern, data, offset)
    if mode == "equals":
        return len(data) - offset == len(pattern) and _matches_at(pattern, data, offset)
    return any(
        _matches_at(pattern, data, pos)
        for pos in range(offset, len(data) - len(pattern) + 1)
    )


def suggest_pattern(samples: Sequence[bytes]) -> str:
    """Literal where all samples agree, ``??`` elsewhere, over the shortest length."""
    if not samples:
        return ""
    length = min(len(s) for s in samples)
    parts = []
    for i in range(length):
        column = {s[i] for s in samples}
        parts.append(f"{samples[0][i]:02x}" if len(column) == 1 else "??")
    while parts and parts[-1] == "??":
        parts.pop()
    return normalize_pattern_text("".join(parts))
