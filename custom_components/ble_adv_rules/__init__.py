"""BLE Adv Rules: turn Bluetooth advertisements into events and sensors."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS
from .runtime import DeviceRuntime
from .services import async_register_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

BleAdvertRulesConfigEntry = ConfigEntry[DeviceRuntime]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the integration (actions are registered here)."""
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: BleAdvertRulesConfigEntry) -> bool:
    """Set up a device: compile its rules, create entities, then start listening."""
    runtime = DeviceRuntime(hass, entry)
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Start after the entities exist so no advertisement is lost between the two.
    await runtime.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BleAdvertRulesConfigEntry) -> bool:
    """Stop listening, then unload the platforms."""
    await entry.runtime_data.async_stop()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        await entry.runtime_data.async_start()
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: BleAdvertRulesConfigEntry) -> None:
    """Reload when options or rule subentries change."""
    hass.config_entries.async_schedule_reload(entry.entry_id)
