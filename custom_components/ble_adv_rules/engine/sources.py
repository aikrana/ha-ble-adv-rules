"""Data sources: which bytes of an advertisement a rule looks at."""
from __future__ import annotations

from dataclasses import dataclass

from .ad import normalize_uuid
from .model import Advert


class SourceError(ValueError):
    """Raised for a source description that cannot be parsed."""


@dataclass(frozen=True)
class Source:
    kind: str  # "raw" | "manufacturer" | "service_data"
    key: int | str | None


def parse_source(text: str) -> Source:
    value = text.strip()
    lowered = value.lower()
    if lowered == "raw":
        return Source("raw", None)
    kind, sep, arg = value.partition(":")
    kind = kind.strip().lower()
    arg = arg.strip()
    if not sep or not arg:
        raise SourceError(f"invalid source: {text!r}")
    if kind == "manufacturer":
        try:
            company = int(arg, 16) if arg.lower().startswith("0x") else int(arg, 10)
        except ValueError:
            raise SourceError(f"invalid company id: {arg!r}") from None
        if not 0 <= company <= 0xFFFF:
            raise SourceError(f"company id out of range: {arg!r}")
        return Source("manufacturer", company)
    if kind == "service_data":
        try:
            return Source("service_data", normalize_uuid(arg))
        except ValueError:
            raise SourceError(f"invalid UUID: {arg!r}") from None
    raise SourceError(f"unknown source kind: {kind!r}")


def source_to_text(source: Source) -> str:
    if source.kind == "raw":
        return "raw"
    if source.kind == "manufacturer":
        return f"manufacturer:0x{int(source.key):04x}"
    return f"service_data:{source.key}"


def resolve(source: Source, advert: Advert) -> bytes | None:
    """Return the bytes a source selects from an advertisement, or None."""
    if source.kind == "raw":
        return advert.raw
    if source.kind == "manufacturer":
        return advert.manufacturer.get(source.key)
    if source.kind == "service_data":
        return advert.service_data.get(source.key)
    return None
