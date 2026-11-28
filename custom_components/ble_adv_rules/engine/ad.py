"""Parsing and normalization of BLE advertising data."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from .model import ADStructure, Advert

_BASE_SUFFIX = "-0000-1000-8000-00805f9b34fb"
_HEX = re.compile(r"[0-9a-fA-F]+")


def parse_ad(raw: bytes) -> list[ADStructure]:
    """Split a packet into AD structures; stop at a zero length or a truncated structure."""
    out: list[ADStructure] = []
    i = 0
    while i < len(raw):
        length = raw[i]
        if length == 0 or i + 1 + length > len(raw):
            break
        out.append(ADStructure(raw[i + 1], bytes(raw[i + 2 : i + 1 + length])))
        i += 1 + length
    return out


def normalize_uuid(text: str) -> str:
    """Return a lower-case 128-bit UUID from a 16/32-bit short form or a full UUID."""
    value = text.strip()
    if value.lower().startswith("0x"):
        value = value[2:]
    compact = value.replace("-", "")
    if not _HEX.fullmatch(compact):
        raise ValueError(f"invalid UUID: {text!r}")
    if "-" not in value and len(compact) in (4, 8):
        return compact.rjust(8, "0").lower() + _BASE_SUFFIX
    if len(compact) == 32:
        c = compact.lower()
        return f"{c[:8]}-{c[8:12]}-{c[12:16]}-{c[16:20]}-{c[20:]}"
    raise ValueError(f"invalid UUID: {text!r}")


def normalize_address(text: str) -> str:
    """Return a MAC address as upper-case AA:BB:CC:DD:EE:FF."""
    compact = text.strip().replace(":", "").replace("-", "")
    if len(compact) != 12 or not _HEX.fullmatch(compact):
        raise ValueError(f"invalid address: {text!r}")
    c = compact.upper()
    return ":".join(c[i : i + 2] for i in range(0, 12, 2))


def _uuid_from_le(data: bytes) -> str:
    """Decode a little-endian 2, 4 or 16 byte UUID as found in a packet."""
    return normalize_uuid(data[::-1].hex())


def _clean_name(name: str | None, address: str) -> str | None:
    """Drop a name that merely repeats the address."""
    if name is None:
        return None
    try:
        if normalize_address(name) == address:
            return None
    except ValueError:
        pass
    return name


def advert_from_raw(
    *,
    address: str,
    rssi: int | None,
    source: str | None,
    time: float,
    raw: bytes,
    name: str | None = None,
) -> Advert:
    """Build an Advert from a raw packet; the packet's name wins over `name`."""
    address = normalize_address(address)
    structures = parse_ad(raw)
    manufacturer: dict[int, bytes] = {}
    service_data: dict[str, bytes] = {}
    uuids: list[str] = []
    packet_name: str | None = None
    for s in structures:
        d = s.data
        if s.type in (0x02, 0x03):
            size = 2
        elif s.type in (0x04, 0x05):
            size = 4
        elif s.type in (0x06, 0x07):
            size = 16
        else:
            size = 0
        if size:
            for j in range(0, len(d) - size + 1, size):
                uuids.append(_uuid_from_le(d[j : j + size]))
        elif s.type in (0x16, 0x20, 0x21):
            size = {0x16: 2, 0x20: 4, 0x21: 16}[s.type]
            if len(d) >= size:
                service_data[_uuid_from_le(d[:size])] = d[size:]
        elif s.type == 0xFF and len(d) >= 2:
            manufacturer[int.from_bytes(d[:2], "little")] = d[2:]
        elif s.type in (0x08, 0x09):
            packet_name = d.decode("utf-8", errors="replace")
    return Advert(
        address=address,
        rssi=rssi,
        source=source,
        time=time,
        name=_clean_name(packet_name if packet_name is not None else name, address),
        raw=bytes(raw),
        manufacturer=manufacturer,
        service_data=service_data,
        service_uuids=tuple(uuids),
        structures=tuple(structures),
    )


def advert_from_fields(
    *,
    address: str,
    rssi: int | None,
    source: str | None,
    time: float,
    name: str | None,
    manufacturer: Mapping[int, bytes | bytearray],
    service_data: Mapping[str, bytes | bytearray],
    service_uuids: Iterable[str],
) -> Advert:
    """Build an Advert from already-decoded fields (no raw packet available)."""
    address = normalize_address(address)
    return Advert(
        address=address,
        rssi=rssi,
        source=source,
        time=time,
        name=_clean_name(name, address),
        raw=None,
        manufacturer={k: bytes(v) for k, v in manufacturer.items()},
        service_data={normalize_uuid(k): bytes(v) for k, v in service_data.items()},
        service_uuids=tuple(normalize_uuid(u) for u in service_uuids),
    )
