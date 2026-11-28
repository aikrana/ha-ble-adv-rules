"""Collect advertisements during a capture and summarise them per device."""
from __future__ import annotations

from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field

from .ad import normalize_address
from .model import Advert, signature
from .pattern import format_hex, suggest_pattern

_MAX_SIGNATURES = 1000


def _norm(address: str) -> str:
    try:
        return normalize_address(address)
    except ValueError:
        return address.strip().upper()


@dataclass
class _Device:
    address: str
    name: str | None = None
    adverts: int = 0
    rssi_max: int | None = None
    sources: set[str] = field(default_factory=set)
    signatures: set[Hashable] = field(default_factory=set)
    kept: list[Advert] = field(default_factory=list)


class CaptureCollector:
    """Accumulate per-device advertisement statistics and distinct payloads."""

    def __init__(
        self,
        started: float,
        *,
        address: str | None = None,
        min_rssi: int | None = None,
        max_payloads: int = 10,
    ) -> None:
        self.started = started
        self._address = _norm(address) if address else None
        self._min_rssi = min_rssi
        self._max_payloads = max_payloads
        self._devices: dict[str, _Device] = {}

    def add(self, advert: Advert) -> None:
        self._record(advert, count=True)

    def merge(self, advert: Advert) -> None:
        """Add an advertisement known only from a cache (no per-packet delivery).

        A payload not seen yet counts once (so ``adverts`` never drops below ``distinct``); one
        already seen does not inflate the count.
        """
        self._record(advert, count=False)

    def _record(self, advert: Advert, *, count: bool) -> None:
        address = _norm(advert.address)
        if self._address is not None and address != self._address:
            return
        if self._min_rssi is not None and advert.rssi is not None and advert.rssi < self._min_rssi:
            return
        dev = self._devices.get(address)
        if dev is None:
            dev = self._devices[address] = _Device(address)
        sig = signature(advert)
        if count or sig not in dev.signatures:
            dev.adverts += 1
        if advert.name:
            dev.name = advert.name
        if advert.rssi is not None and (dev.rssi_max is None or advert.rssi > dev.rssi_max):
            dev.rssi_max = advert.rssi
        if advert.source:
            dev.sources.add(advert.source)
        if sig not in dev.signatures and len(dev.signatures) < _MAX_SIGNATURES:
            dev.signatures.add(sig)
            if len(dev.kept) < self._max_payloads:
                dev.kept.append(advert)

    def distinct_adverts(self, address: str) -> list[Advert]:
        dev = self._devices.get(_norm(address))
        return list(dev.kept) if dev else []

    def _sorted(self) -> list[_Device]:
        return sorted(
            self._devices.values(),
            key=lambda d: (
                -len(d.signatures),
                d.rssi_max is None,
                -(d.rssi_max if d.rssi_max is not None else 0),
            ),
        )

    @staticmethod
    def _summary(dev: _Device) -> dict:
        return {
            "address": dev.address,
            "name": dev.name,
            "adverts": dev.adverts,
            "distinct": len(dev.signatures),
            "rssi_max": dev.rssi_max,
        }

    def candidates(self, limit: int = 30) -> list[dict]:
        return [self._summary(d) for d in self._sorted()[:limit]]

    def report(self, *, changed_only: bool = False, max_devices: int = 20, now: float) -> dict:
        devices = []
        for dev in self._sorted():
            if changed_only and len(dev.signatures) < 2:
                continue
            if len(devices) >= max_devices:
                break
            entry = self._summary(dev)
            raws = [a.raw for a in dev.kept if a.raw is not None]
            entry["sources"] = sorted(dev.sources)
            entry["suggested_pattern"] = suggest_pattern(raws)
            entry["payloads"] = [
                {
                    "t": round(a.time - self.started, 2),
                    "rssi": a.rssi,
                    "source": a.source,
                    "raw": a.raw.hex() if a.raw is not None else None,
                    "manufacturer": {f"0x{k:04x}": v.hex() for k, v in a.manufacturer.items()},
                    "service_data": {k: v.hex() for k, v in a.service_data.items()},
                }
                for a in dev.kept
            ]
            devices.append(entry)
        return {"duration": round(now - self.started, 2), "devices": devices}


def format_table(samples: Sequence[bytes], max_rows: int = 10) -> str:
    """Render samples as hex rows under a byte-offset ruler (groups of 4 bytes)."""
    rows = list(samples)[:max_rows]
    if not rows:
        return ""
    width = max(2, len(str(len(rows))))
    longest = max(len(s) for s in rows)
    ruler = " ".join(str(off).ljust(8) for off in range(0, longest, 4)).rstrip()
    lines = [" " * (width + 2) + ruler]
    lines += [f"{i:>{width}}  {format_hex(s)}" for i, s in enumerate(rows, 1)]
    return "\n".join(lines)
