"""Data model for received BLE advertisements."""
from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass


@dataclass(frozen=True)
class ADStructure:
    """One length-type-value structure of an advertisement."""

    type: int
    data: bytes


@dataclass(frozen=True)
class Advert:
    """A received advertisement, decoded into its fields."""

    address: str
    rssi: int | None
    source: str | None
    time: float
    name: str | None
    raw: bytes | None
    manufacturer: dict[int, bytes]
    service_data: dict[str, bytes]
    service_uuids: tuple[str, ...]
    structures: tuple[ADStructure, ...] = ()


def fields_signature(advert: Advert) -> Hashable:
    """Identify an advertisement by its decoded fields only, ignoring the raw packet.

    Home Assistant's restored history entries carry no raw bytes, so this is the common
    ground between a remembered packet and a live one.
    """
    return (
        frozenset(advert.manufacturer.items()),
        frozenset(advert.service_data.items()),
        advert.name,
    )


def signature(advert: Advert) -> Hashable:
    """Identify an advertisement's content: the raw packet, or its decoded fields."""
    if advert.raw is not None:
        return advert.raw
    return fields_signature(advert)
