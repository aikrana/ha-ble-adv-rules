"""Sensors: one per sensor rule, plus a disabled-by-default diagnostic sensor."""
from __future__ import annotations

import logging
import math
import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.bluetooth import MONOTONIC_TIME
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SENSOR_MIN_WRITE_INTERVAL, TEMPLATE_ERROR_LOG_INTERVAL
from .engine.model import Advert
from .engine.pattern import format_hex
from .entity import device_info
from .rules import SensorRule

if TYPE_CHECKING:
    from . import BleAdvertRulesConfigEntry
    from .runtime import DeviceRuntime

_STATE_MAX_LENGTH = 255
_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BleAdvertRulesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one sensor per sensor rule and the diagnostic sensor.

    Every entity of the device is added without a config subentry: a device belongs to one
    subentry (or to none), so entities from several subentries sharing it would move the
    device and Home Assistant would drop their registry entries.
    """
    runtime = entry.runtime_data
    _remove_orphaned_rule_sensors(hass, entry)
    async_add_entities(
        [BleAdvertRuleSensor(entry, runtime, rule) for rule in runtime.sensor_rules]
        + [BleAdvertLastAdvertisementSensor(entry, runtime)]
    )


def _remove_orphaned_rule_sensors(hass: HomeAssistant, entry: BleAdvertRulesConfigEntry) -> None:
    """Drop registry entries of sensor rules that no longer exist.

    Without a config subentry Home Assistant no longer removes a deleted rule's entity.
    A rule that still exists (even if it fails to compile) keeps its entry.
    """
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_"
    keep = {f"{prefix}{subentry_id}" for subentry_id in entry.subentries}
    keep.add(f"{prefix}last_advertisement")
    for entity in list(er.async_entries_for_config_entry(registry, entry.entry_id)):
        if (
            entity.domain == "sensor"
            and entity.platform == DOMAIN
            and entity.unique_id.startswith(prefix)
            and entity.unique_id not in keep
        ):
            registry.async_remove(entity.entity_id)


def _coerce_enum(enum_cls: Any, value: str | None) -> Any:
    if not value:
        return None
    try:
        return enum_cls(value)
    except ValueError:
        return None


def _as_number(value: Any) -> int | float | None:
    """Return value as a finite number, or None when it is not one."""
    if isinstance(value, bool):
        return None
    try:
        number = value if isinstance(value, (int, float)) else float(str(value).strip())
    except ValueError:
        return None
    if isinstance(number, float) and not math.isfinite(number):
        return None
    return number


class BleAdvertRuleSensor(SensorEntity):
    """A value extracted from advertisements by a sensor rule."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_native_value = None

    def __init__(
        self, entry: BleAdvertRulesConfigEntry, runtime: DeviceRuntime, rule: SensorRule
    ) -> None:
        self._runtime = runtime
        self._rule = rule
        self._last_write: float | None = None
        self._expire_cancel: Any = None
        # Monotonic time of the last advertisement known to feed this sensor.
        self._last_heard: float | None = None
        self._last_warning: float | None = None
        self._attr_unique_id = f"{entry.entry_id}_{rule.subentry_id}"
        self._attr_name = rule.title
        self._attr_device_info = device_info(entry)
        self._attr_native_unit_of_measurement = rule.unit
        self._attr_device_class = _coerce_enum(SensorDeviceClass, rule.device_class)
        self._attr_state_class = _coerce_enum(SensorStateClass, rule.state_class)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runtime.register_sensor(self._rule.subentry_id, self))

    async def async_will_remove_from_hass(self) -> None:
        self._cancel_expiry()
        await super().async_will_remove_from_hass()

    def _cancel_expiry(self) -> None:
        if self._expire_cancel is not None:
            cancel, self._expire_cancel = self._expire_cancel, None
            cancel()

    def _arm_expiry(self, delay: float) -> None:
        self._cancel_expiry()
        self._expire_cancel = async_call_later(self.hass, delay, self._async_expire)

    @property
    def needs_value(self) -> bool:
        """True while the sensor has no value yet or is unavailable."""
        return self._attr_native_value is None or not self._attr_available

    @callback
    def async_touch(self, heard: float) -> None:
        """A duplicate of an advertisement that fed this sensor was heard: keep it alive.

        The timer is not re-armed per packet; the expiry callback checks the time instead.
        A sensor that expired is made available again, with the value it had.
        """
        if self._last_heard is None or heard > self._last_heard:
            self._last_heard = heard
        expire_after = self._rule.expire_after
        if self._attr_available or expire_after <= 0 or self.hass is None:
            return
        remaining = expire_after - (MONOTONIC_TIME() - heard)
        if remaining > 0:
            self._attr_available = True
            self._arm_expiry(remaining)
            self.async_write_ha_state()

    @callback
    def _async_expire(self, _now: datetime) -> None:
        """Become unavailable unless a matching advertisement was heard recently."""
        self._expire_cancel = None
        expire_after = self._rule.expire_after
        heard = self._last_heard
        # Home Assistant does not re-deliver unchanged data; its cache knows when it was heard.
        cached = self._runtime.async_last_heard(self._rule.subentry_id)
        if cached is not None and (heard is None or cached > heard):
            heard = self._last_heard = cached
        if heard is not None:
            remaining = expire_after - (MONOTONIC_TIME() - heard)
            if remaining > 0:
                self._arm_expiry(remaining)
                return
        self._attr_available = False
        self.async_write_ha_state()

    @callback
    def async_handle_value(self, value: Any, advert: Advert) -> None:
        """Take a new value; throttle writes of unchanged values."""
        rule = self._rule
        if rule.device_class or rule.state_class or rule.unit:
            number = _as_number(value)
            if number is None:
                # Keep the previous value and let the expiry timer run out.
                now = time.monotonic()
                last = self._last_warning
                if last is None or now - last >= TEMPLATE_ERROR_LOG_INTERVAL:
                    self._last_warning = now
                    _LOGGER.warning(
                        "Ignoring non-numeric value %r for numeric sensor %s", value, rule.title
                    )
                return
            value = number
        elif isinstance(value, str) and len(value) > _STATE_MAX_LENGTH:
            # A state longer than 255 characters makes Home Assistant log an error per write.
            value = value[:_STATE_MAX_LENGTH]
        if rule.expire_after > 0:
            remaining = rule.expire_after - (MONOTONIC_TIME() - advert.time)
            if remaining <= 0:
                # Seeded from an advertisement older than the expiry time: not a live value.
                return
            self._last_heard = advert.time
            self._arm_expiry(remaining)
        now = time.monotonic()
        recovered = not self._attr_available
        changed = value != self._attr_native_value
        due = self._last_write is None or now - self._last_write >= SENSOR_MIN_WRITE_INTERVAL
        self._attr_native_value = value
        self._attr_available = True
        if changed or recovered or due:
            self._last_write = now
            self.async_write_ha_state()


class BleAdvertLastAdvertisementSensor(SensorEntity):
    """The most recent accepted advertisement, for building rules."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "last_advertisement"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_native_value = None
    # Bulky or fast-changing attributes are not worth recording.
    _unrecorded_attributes = frozenset({"structures", "matched", "received", "rssi", "source"})

    def __init__(self, entry: BleAdvertRulesConfigEntry, runtime: DeviceRuntime) -> None:
        self._runtime = runtime
        self._attr_unique_id = f"{entry.entry_id}_last_advertisement"
        self._attr_device_info = device_info(entry)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._runtime.register_diagnostic(self))

    @staticmethod
    def _state(advert: Advert) -> str | None:
        payload: bytes | None = advert.raw
        if not payload and advert.manufacturer:
            payload = next(iter(advert.manufacturer.values()))
        if not payload and advert.service_data:
            payload = next(iter(advert.service_data.values()))
        if not payload:
            return None
        return format_hex(payload)[:_STATE_MAX_LENGTH]

    @callback
    def async_handle_advert(self, advert: Advert, matched: list[str]) -> None:
        """Record the advertisement and the titles of the rules it matched."""
        self._attr_native_value = self._state(advert)
        self._attr_extra_state_attributes = {
            "rssi": advert.rssi,
            "source": advert.source,
            "address": advert.address,
            "name": advert.name,
            "structures": [
                {"type": f"0x{s.type:02x}", "data": s.data.hex()} for s in advert.structures
            ],
            "matched": list(matched),
            # `advert.time` is monotonic: a remembered (seeded) packet is older than now.
            "received": (
                dt_util.utcnow() - timedelta(seconds=max(0.0, MONOTONIC_TIME() - advert.time))
            ).isoformat(),
        }
        self.async_write_ha_state()
