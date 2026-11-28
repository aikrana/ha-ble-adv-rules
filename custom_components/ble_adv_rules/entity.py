"""Shared entity helpers."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo

from .const import CONF_ADDRESS, DOMAIN


def device_info(entry: ConfigEntry) -> DeviceInfo:
    """The device shared by every entity of a config entry."""
    config: dict[str, Any] = {**entry.data, **entry.options}
    kwargs: dict[str, Any] = {
        "identifiers": {(DOMAIN, entry.entry_id)},
        "name": entry.title,
        "model": "BLE advertiser",
    }
    address = config.get(CONF_ADDRESS)
    if address:
        kwargs["connections"] = {(CONNECTION_BLUETOOTH, str(address).upper())}
    return DeviceInfo(**kwargs)
