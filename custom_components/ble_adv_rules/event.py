"""Event entity: one per device, fires for every matching event rule."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CONF_EVENT_DEVICE_CLASS,
    DEFAULT_EVENT_DEVICE_CLASS,
    DOMAIN,
    SUBENTRY_EVENT_RULE,
)
from .engine.model import Advert
from .engine.pattern import format_hex
from .entity import device_info
from .rules import EventRule

if TYPE_CHECKING:
    from . import BleAdvertRulesConfigEntry
    from .runtime import DeviceRuntime


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BleAdvertRulesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the device's event entity when it has at least one event rule."""
    runtime = entry.runtime_data
    if runtime.event_rules:
        async_add_entities([BleAdvertEventEntity(entry, runtime)])
        return
    if any(sub.subentry_type == SUBENTRY_EVENT_RULE for sub in entry.subentries.values()):
        # Rules exist but none compiles: keep the entity registered so automations survive.
        return
    # No event rules left: drop the entity the last rule created, or it lingers as unavailable.
    registry = er.async_get(hass)
    if entity_id := registry.async_get_entity_id("event", DOMAIN, f"{entry.entry_id}_event"):
        registry.async_remove(entity_id)


def _device_class(value: Any) -> EventDeviceClass | None:
    if not value or value == "none":
        return None
    try:
        return EventDeviceClass(value)
    except ValueError:
        return None


class BleAdvertEventEntity(EventEntity):
    """Fires an event whenever an advertisement matches one of the event rules."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(self, entry: BleAdvertRulesConfigEntry, runtime: DeviceRuntime) -> None:
        self._runtime = runtime
        self._attr_unique_id = f"{entry.entry_id}_event"
        self._attr_device_info = device_info(entry)
        # Event types are fixed at construction; rule changes reload the entry.
        self._attr_event_types = list(
            dict.fromkeys(rule.event_type for rule in runtime.event_rules)
        )
        self._attr_device_class = _device_class(
            runtime.config.get(CONF_EVENT_DEVICE_CLASS, DEFAULT_EVENT_DEVICE_CLASS)
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runtime.register_event_entity(self))

    @callback
    def async_handle_rule(self, rule: EventRule, advert: Advert, data: bytes | None) -> None:
        """Fire the rule's event type with the advertisement's details."""
        self._trigger_event(
            rule.event_type,
            {
                "rule": rule.title,
                "address": advert.address,
                "rssi": advert.rssi,
                "source": advert.source,
                "data": format_hex(data) if data else None,
                "raw": advert.raw.hex() if advert.raw else None,
            },
        )
        self.async_write_ha_state()
