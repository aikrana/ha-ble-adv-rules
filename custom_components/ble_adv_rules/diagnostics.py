"""Diagnostics for BLE Adv Rules."""
from __future__ import annotations

import re
from typing import Any

from homeassistant.components.bluetooth import MONOTONIC_TIME
from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_ADDRESS

# Redacted at any depth. The scanner `source` is redacted only in the history items below:
# in rules and fingerprints `source` names the data source (e.g. `raw`) and is needed.
TO_REDACT = {CONF_ADDRESS}

_MAC = re.compile(r"(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}")


def _scrub(text: str) -> str:
    """Titles default to the device address; hide any address inside them."""
    return _MAC.sub("**REDACTED**", text)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return the entry, its rule subentries and the recent accepted advertisements."""
    history: list[dict[str, Any]] = []
    now = MONOTONIC_TIME()
    runtime = getattr(entry, "runtime_data", None)
    if runtime is not None:
        matched = list(runtime.history_matched)
        for index, advert in enumerate(runtime.history):
            history.append(
                {
                    "age": round(now - advert.time, 1),  # seconds before this download
                    "rssi": advert.rssi,
                    "source": advert.source,
                    "raw": advert.raw.hex() if advert.raw is not None else None,
                    "matched": matched[index] if index < len(matched) else [],
                }
            )
    data = {
        "entry": {
            "title": _scrub(entry.title),
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "subentries": [
            {
                "type": subentry.subentry_type,
                "title": _scrub(subentry.title),
                "data": dict(subentry.data),
            }
            for subentry in entry.subentries.values()
        ],
        "history": history,
    }
    data["history"] = async_redact_data(history, {"source"})  # scanner or proxy address
    return async_redact_data(data, TO_REDACT)
