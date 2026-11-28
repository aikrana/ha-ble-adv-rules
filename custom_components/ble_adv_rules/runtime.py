"""Advertisement dispatch and the per-device rule pipeline."""
from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth import (
    MONOTONIC_TIME,
    BluetoothCallbackMatcher,
    BluetoothCallbackReplay,
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    CONF_ADDRESS,
    CONF_DEDUPE_WINDOW,
    DEDUPE_CACHE_SIZE,
    CONF_FINGERPRINT,
    DEFAULT_DEDUPE_WINDOW,
    DOMAIN,
    HISTORY_SIZE,
    FIRST_LIVE_MIN_SPAN,
    RECHECK_INTERVAL,
)
from .engine.ad import advert_from_fields, advert_from_raw
from .engine.capture import CaptureCollector
from .engine.dedupe import Deduper, SignatureMap
from .engine.model import Advert, fields_signature, signature
from .rules import CompiledMatcher, EventRule, SensorRule, compile_matcher, compile_rules

_LOGGER = logging.getLogger(__name__)

_DISPATCHER_KEY = "dispatcher"


def advert_from_service_info(info: BluetoothServiceInfoBleak) -> Advert:
    """Decode a Home Assistant service info; the raw packet wins when present."""
    if info.raw:
        return advert_from_raw(
            address=info.address,
            rssi=info.rssi,
            source=info.source,
            time=info.time,
            raw=bytes(info.raw),
            name=info.name,
        )
    return advert_from_fields(
        address=info.address,
        rssi=info.rssi,
        source=info.source,
        time=info.time,
        name=info.name,
        manufacturer=info.manufacturer_data,
        service_data=info.service_data,
        service_uuids=info.service_uuids,
    )


@callback
def async_merge_cached_adverts(hass: HomeAssistant, collector: CaptureCollector) -> None:
    """Add what Home Assistant heard during a capture but did not dispatch.

    The Bluetooth manager skips change-driven callbacks for a packet whose data equals the
    previous one, but still refreshes the cached service info's ``time``. A device repeating
    identical bytes is therefore only visible there.
    """
    for info in bluetooth.async_discovered_service_info(hass, connectable=False):
        if info.time < collector.started:
            continue
        try:
            collector.merge(advert_from_service_info(info))
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not decode advertisement from %s", info.address, exc_info=True)


class AllAdvertsDispatcher:
    """One shared registration that fans every advertisement out to subscribers."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._subscribers: list[Callable[[Advert], None]] = []
        self._unregister: Callable[[], None] | None = None
        self._registered_at = 0.0

    @callback
    def subscribe(self, cb: Callable[[Advert], None]) -> Callable[[], None]:
        if self._unregister is None:
            # Register first: if it raises, no subscriber has been added.
            registered_at = MONOTONIC_TIME()
            self._unregister = bluetooth.async_register_callback(
                self._hass,
                self._async_handle,
                BluetoothCallbackMatcher(connectable=False),
                BluetoothScanningMode.PASSIVE,
                replay=BluetoothCallbackReplay.DISABLED,
            )
            self._registered_at = registered_at
        self._subscribers.append(cb)

        @callback
        def unsubscribe() -> None:
            try:
                self._subscribers.remove(cb)
            except ValueError:
                return
            if not self._subscribers and self._unregister is not None:
                unregister, self._unregister = self._unregister, None
                unregister()

        return unsubscribe

    @callback
    def _async_handle(self, info: BluetoothServiceInfoBleak, change: BluetoothChange) -> None:
        if info.time < self._registered_at:
            return
        try:
            advert = advert_from_service_info(info)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not decode advertisement from %s", info.address, exc_info=True)
            return
        for subscriber in list(self._subscribers):
            try:
                subscriber(advert)
            except Exception:  # noqa: BLE001 - one subscriber must not break the others
                _LOGGER.exception("Advertisement subscriber failed")


@callback
def async_get_dispatcher(hass: HomeAssistant) -> AllAdvertsDispatcher:
    """Return the single all-advertisements dispatcher of this Home Assistant instance."""
    domain_data: dict[str, Any] = hass.data.setdefault(DOMAIN, {})
    dispatcher = domain_data.get(_DISPATCHER_KEY)
    if dispatcher is None:
        dispatcher = domain_data[_DISPATCHER_KEY] = AllAdvertsDispatcher(hass)
    return dispatcher


def _remover(listeners: list, item: Any) -> Callable[[], None]:
    @callback
    def remove() -> None:
        try:
            listeners.remove(item)
        except ValueError:
            pass

    return remove


class DeviceRuntime:
    """Receives a device's advertisements and runs its rules."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.config: dict[str, Any] = {**entry.data, **entry.options}
        self.history: deque[Advert] = deque(maxlen=HISTORY_SIZE)
        # Rule titles matched by each history item (same length and order as history).
        self.history_matched: deque[list[str]] = deque(maxlen=HISTORY_SIZE)
        self.event_rules: list[EventRule]
        self.sensor_rules: list[SensorRule]
        self.event_rules, self.sensor_rules = compile_rules(hass, entry)
        self._fingerprint: CompiledMatcher | None = None
        self._fingerprint_broken = False
        fingerprint = self.config.get(CONF_FINGERPRINT)
        if fingerprint:
            try:
                self._fingerprint = compile_matcher(hass, fingerprint, "fingerprint")
            except Exception as err:  # noqa: BLE001
                # A device whose fingerprint cannot be compiled must not match everything.
                self._fingerprint_broken = True
                _LOGGER.error("Invalid fingerprint for %s: %s", entry.title, err)
        try:
            window = float(self.config.get(CONF_DEDUPE_WINDOW, DEFAULT_DEDUPE_WINDOW))
        except (TypeError, ValueError):
            window = DEFAULT_DEDUPE_WINDOW
        self._deduper = Deduper(window, DEDUPE_CACHE_SIZE)
        # A device still repeating its remembered press shows up within this long after start.
        self._first_live_span = max(window, FIRST_LIVE_MIN_SPAN)
        # signature -> ids of the sensor rules that matched it when it was accepted
        # (every accepted packet is recorded under its raw and its fields-only signature)
        self._signature_sensors = SignatureMap(2 * DEDUPE_CACHE_SIZE)
        self._sensor_rules_by_id = {rule.subentry_id: rule for rule in self.sensor_rules}
        self._event_entities: list[Any] = []
        self._sensors: list[tuple[str, Any]] = []
        self._diagnostics: list[Any] = []
        self._captures: list[CaptureCollector] = []
        self._unsubscribe: Callable[[], None] | None = None
        self._registered_at = 0.0
        # Change-driven path only: periodic re-check of Home Assistant's cached advertisement.
        self._cancel_recheck: Callable[[], None] | None = None
        self._last_packet_time = 0.0
        # Per-packet path only: fields-only signature of the remembered (seeded) advertisement,
        # until the first live packet has been compared with it (or too much time has passed).
        self._first_live_fields: Any = None

    # --- lifecycle -------------------------------------------------------

    async def async_start(self) -> None:
        if self._unsubscribe is not None:
            return
        address = self.config.get(CONF_ADDRESS)
        self._registered_at = MONOTONIC_TIME()
        self._first_live_fields = None
        if address:
            register_per_packet = getattr(bluetooth, "async_register_advertisement_callback", None)
            self._async_seed(str(address), per_packet=register_per_packet is not None)
            if register_per_packet is not None:
                self._unsubscribe = register_per_packet(
                    self.hass, self._async_handle_info, address
                )
            else:
                self._unsubscribe = bluetooth.async_register_callback(
                    self.hass,
                    self._async_handle_info,
                    BluetoothCallbackMatcher(address=address, connectable=False),
                    BluetoothScanningMode.PASSIVE,
                    replay=BluetoothCallbackReplay.DISABLED,
                )
                # Identical repeats are not dispatched here: look at the cache from time to time.
                self._cancel_recheck = async_track_time_interval(
                    self.hass, self._async_recheck, timedelta(seconds=RECHECK_INTERVAL)
                )
        elif self._fingerprint is not None:
            self._unsubscribe = async_get_dispatcher(self.hass).subscribe(self._async_handle_advert)
        else:
            _LOGGER.warning(
                "Device %s has neither an address nor a usable fingerprint; it will not match",
                self.entry.title,
            )

    @callback
    def _async_seed(self, address: str, *, per_packet: bool) -> None:
        """Take the last known advertisement as the starting state.

        Home Assistant only dispatches *changed* data, and replay is disabled, so a device
        that keeps repeating the same bytes would otherwise never reach the rules after a
        reload or restart. The seed feeds sensor rules, the diagnostic sensor and the
        history, and primes the duplicate filter (from the registration time, not from when
        the packet was heard); it never fires event rules.
        """
        info = bluetooth.async_last_service_info(self.hass, address, connectable=False)
        if info is None:
            return
        self._last_packet_time = info.time
        try:
            advert = advert_from_service_info(info)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not decode advertisement from %s", address, exc_info=True)
            return
        if per_packet:
            # The first live packet may be this very press repeating (see _process).
            self._first_live_fields = fields_signature(advert)
        try:
            self._process(advert, seed=True, dedupe_time=self._registered_at)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Failed to seed state for %s", self.entry.title)

    @callback
    def _async_recheck(self, _now: Any) -> None:
        """Look at the cached advertisement: feed it, or keep the sensors it fed alive."""
        try:
            self._recheck()
        except Exception:  # noqa: BLE001 - never raise into the event loop
            _LOGGER.exception("Failed to re-check the advertisement cache for %s", self.entry.title)

    def _recheck(self) -> None:
        address = self.config.get(CONF_ADDRESS)
        if not address or not (self.sensor_rules or self._diagnostics):
            return
        info = bluetooth.async_last_service_info(self.hass, str(address), connectable=False)
        if info is None or info.time <= self._last_packet_time:
            return
        self._last_packet_time = info.time
        try:
            advert = advert_from_service_info(info)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not decode advertisement from %s", address, exc_info=True)
            return
        if self._fingerprint_broken or (
            self._fingerprint is not None and not self._fingerprint.matches(advert)
        ):
            return
        if signature(advert) in self._signature_sensors:
            # Same bytes as before, heard again: the sensors it fed are alive (or back).
            self._feed_duplicate(advert)
            return
        # New content that Home Assistant did not dispatch (e.g. raw bytes after a restored entry).
        self._process(advert, seed=True, dedupe_time=MONOTONIC_TIME())

    @callback
    def async_last_heard(self, subentry_id: str) -> float | None:
        """Monotonic time Home Assistant last heard an advertisement feeding this sensor.

        Only known for address-bound devices (the cached service info is per address) and
        only when that advertisement's signature fed the sensor rule when it was accepted.
        """
        address = self.config.get(CONF_ADDRESS)
        if not address:
            return None
        info = bluetooth.async_last_service_info(self.hass, str(address), connectable=False)
        if info is None:
            return None
        try:
            advert = advert_from_service_info(info)
        except Exception:  # noqa: BLE001
            return None
        if subentry_id in self._signature_sensors.lookup(signature(advert)):
            return info.time
        # A restored (raw-less) entry and a live one differ in raw only: the fields-only entry
        # counts too, but only if this sensor's rule accepts the packet.
        if subentry_id in self._signature_sensors.lookup(fields_signature(advert)):
            rule = self._sensor_rules_by_id.get(subentry_id)
            try:
                if rule is not None and (rule.matcher is None or rule.matcher.matches(advert)):
                    return info.time
            except Exception:  # noqa: BLE001
                return None
        return None

    async def async_stop(self) -> None:
        if self._cancel_recheck is not None:
            cancel, self._cancel_recheck = self._cancel_recheck, None
            cancel()
        if self._unsubscribe is not None:
            unsubscribe, self._unsubscribe = self._unsubscribe, None
            unsubscribe()

    # --- listener registration -------------------------------------------

    @callback
    def register_event_entity(self, entity: Any) -> Callable[[], None]:
        self._event_entities.append(entity)
        return _remover(self._event_entities, entity)

    @callback
    def register_sensor(self, subentry_id: str, entity: Any) -> Callable[[], None]:
        item = (subentry_id, entity)
        self._sensors.append(item)
        return _remover(self._sensors, item)

    @callback
    def register_diagnostic(self, entity: Any) -> Callable[[], None]:
        self._diagnostics.append(entity)
        return _remover(self._diagnostics, entity)

    @callback
    def async_merge_last_service_info(self, collector: CaptureCollector) -> None:
        """Add the cached advertisement to a capture when it was heard during the window."""
        address = self.config.get(CONF_ADDRESS)
        if not address:
            return
        info = bluetooth.async_last_service_info(self.hass, str(address), connectable=False)
        if info is None or info.time < collector.started:
            return
        try:
            advert = advert_from_service_info(info)
            if self._fingerprint_broken or (
                self._fingerprint is not None and not self._fingerprint.matches(advert)
            ):
                return
            collector.merge(advert)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not decode advertisement from %s", address, exc_info=True)

    @callback
    def add_capture(self, collector: CaptureCollector) -> Callable[[], None]:
        self._captures.append(collector)
        return _remover(self._captures, collector)

    # --- advertisement handling ------------------------------------------

    @callback
    def _async_handle_info(
        self, info: BluetoothServiceInfoBleak, change: BluetoothChange | None = None
    ) -> None:
        # Replay is disabled; this also drops any history delivered anyway.
        if info.time < self._registered_at:
            return
        if info.time > self._last_packet_time:
            self._last_packet_time = info.time
        try:
            advert = advert_from_service_info(info)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Could not decode advertisement from %s", info.address, exc_info=True)
            return
        self._async_handle_advert(advert)

    @callback
    def _async_handle_advert(self, advert: Advert) -> None:
        try:
            self._process(advert)
        except Exception:  # noqa: BLE001 - never raise into the Bluetooth callback
            _LOGGER.exception("Failed to process advertisement for %s", self.entry.title)

    def _feed_duplicate(self, advert: Advert) -> None:
        """A repeat of an accepted advertisement: the sensors it fed have been heard again.

        A sensor that has no value yet, or went unavailable, gets the value instead.
        """
        fed = self._signature_sensors.lookup(signature(advert)) | self._signature_sensors.lookup(
            fields_signature(advert)
        )
        for subentry_id, entity in list(self._sensors):
            if subentry_id not in fed:
                continue
            try:
                rule = self._sensor_rules_by_id.get(subentry_id)
                if rule is not None and rule.matcher is not None and not rule.matcher.matches(advert):
                    continue  # the rule rejects this packet (it differs outside the decoded fields)
                if entity.needs_value and rule is not None:
                    value = rule.value(advert)
                    if value is not None:
                        entity.async_handle_value(value, advert)
                        continue
                entity.async_touch(advert.time)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Sensor entity failed for subentry %s", subentry_id)

    def _process(
        self, advert: Advert, *, seed: bool = False, dedupe_time: float | None = None
    ) -> None:
        if self._fingerprint_broken:
            return
        if self._fingerprint is not None and not self._fingerprint.matches(advert):
            return
        quiet = seed
        if not seed and self._first_live_fields is not None:
            # The first live packet equal to the remembered one is that press repeating.
            within = advert.time - self._registered_at <= self._first_live_span
            quiet = within and fields_signature(advert) == self._first_live_fields
            self._first_live_fields = None
        # Dedupe before any rule runs so one press heard by two scanners fires once.
        sig = signature(advert)
        if not self._deduper.accept(sig, advert.time if dedupe_time is None else dedupe_time):
            self._feed_duplicate(advert)
            return

        matched: list[str] = []
        event_hits: list[tuple[EventRule, bytes | None]] = []
        for rule in () if quiet else self.event_rules:
            try:
                if rule.matcher.matches(advert):
                    matched.append(rule.title)
                    event_hits.append((rule, rule.matcher.data(advert)))
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Event rule %s failed", rule.title)
        sensor_hits: list[tuple[SensorRule, Any]] = []
        for rule in self.sensor_rules:
            try:
                if rule.matcher is not None and not rule.matcher.matches(advert):
                    continue
                value = rule.value(advert)
                if value is None:
                    continue
                matched.append(rule.title)
                sensor_hits.append((rule, value))
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Sensor rule %s failed", rule.title)

        fed = {rule.subentry_id for rule, _ in sensor_hits}
        self._signature_sensors.record(sig, fed)
        fields_sig = fields_signature(advert)
        if fields_sig != sig:
            self._signature_sensors.record(fields_sig, fed)
        self.history.append(advert)
        self.history_matched.append(list(matched))

        for entity in list(self._diagnostics):
            try:
                entity.async_handle_advert(advert, list(matched))
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Diagnostic listener failed")
        for rule, data in event_hits:
            for entity in list(self._event_entities):
                try:
                    entity.async_handle_rule(rule, advert, data)
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Event entity failed for rule %s", rule.title)
        for rule, value in sensor_hits:
            for subentry_id, entity in list(self._sensors):
                if subentry_id != rule.subentry_id:
                    continue
                try:
                    entity.async_handle_value(value, advert)
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Sensor entity failed for rule %s", rule.title)
        for collector in list(self._captures):
            try:
                collector.add(advert)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Capture listener failed")
