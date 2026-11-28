"""Extract a number from a byte payload."""
from __future__ import annotations

from dataclasses import dataclass


class ExtractError(ValueError):
    """Raised by validate_spec for an invalid byte-value spec."""


@dataclass(frozen=True)
class ByteValueSpec:
    offset: int
    length: int
    byte_order: str  # "little" | "big"
    signed: bool
    scale: float = 1.0
    add: float = 0.0
    precision: int | None = None


def validate_spec(spec: ByteValueSpec) -> None:
    if spec.offset < 0:
        raise ExtractError("offset must be >= 0")
    if not 1 <= spec.length <= 8:
        raise ExtractError("length must be 1..8")
    if spec.byte_order not in ("little", "big"):
        raise ExtractError("byte_order must be little or big")
    if spec.precision is not None and not 0 <= spec.precision <= 6:
        raise ExtractError("precision must be 0..6")


def extract_value(spec: ByteValueSpec, data: bytes) -> int | float | None:
    """Return the value, or None when the data is too short (or the spec unusable).

    Never raises: specs are checked by validate_spec when they are configured.
    """
    if (
        spec.offset < 0
        or spec.length < 1
        or spec.byte_order not in ("little", "big")
        or len(data) < spec.offset + spec.length
    ):
        return None
    raw = int.from_bytes(
        data[spec.offset : spec.offset + spec.length], spec.byte_order, signed=spec.signed
    )
    if spec.scale == 1 and spec.add == 0 and spec.precision is None:
        return raw
    value = raw * spec.scale + spec.add
    if spec.precision is not None:
        value = round(value, spec.precision)
    return float(value)
