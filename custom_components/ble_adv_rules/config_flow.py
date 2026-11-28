"""Config flow (device setup with discovery) and options flow of BLE Adv Rules."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from homeassistant.components.bluetooth import MONOTONIC_TIME
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .compat import vol
from .const import CONF_ADDRESS, CONF_FINGERPRINT, DOMAIN, SUBENTRY_EVENT_RULE, SUBENTRY_SENSOR_RULE
from .engine.capture import CaptureCollector, format_table
from .engine.pattern import suggest_pattern
from .engine.validate import coerce_int, device_unique_id, validate_device
from .flow_helpers import (
    FINGERPRINT_PREFIX,
    device_defaults,
    device_schema,
    template_errors,
)
from .runtime import async_get_dispatcher, async_merge_cached_adverts
from .subentry_flows import EventRuleSubentryFlow, SensorRuleSubentryFlow

DEFAULT_DISCOVER_DURATION = 15
MAX_SAMPLES_SHOWN = 5


def _validated_device(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Validate the device form, including the fingerprint template."""
    data, errors = validate_device(user_input)
    if data is not None:
        errors = template_errors(hass, data.get(CONF_FINGERPRINT), FINGERPRINT_PREFIX)
        if errors:
            data = None
    return data, errors


def _candidate_label(candidate: dict[str, Any]) -> str:
    rssi = candidate["rssi_max"]
    return (
        f"{candidate['address']} · {candidate['name'] or '—'} · "
        f"{candidate['distinct']} payloads · {rssi if rssi is not None else '?'} dBm"
    )


class BleAdvertRulesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a device: pick it from a short Bluetooth scan or enter it manually."""

    VERSION = 1

    def __init__(self) -> None:
        self._duration = DEFAULT_DISCOVER_DURATION
        self._min_rssi: int | None = None
        self._collector: CaptureCollector | None = None
        self._unsubscribe: Callable[[], None] | None = None
        self._task: asyncio.Task[None] | None = None
        self._candidates: list[dict[str, Any]] = []
        self._prefill: dict[str, Any] = {}
        self._samples: list[bytes] = []
        self._suggested = ""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """The options flow reads the entry through ``self.config_entry``."""
        return BleAdvertRulesOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Event rules and sensor rules are subentries of a device."""
        return {
            SUBENTRY_EVENT_RULE: EventRuleSubentryFlow,
            SUBENTRY_SENSOR_RULE: SensorRuleSubentryFlow,
        }

    # --- listening plumbing ----------------------------------------------

    @callback
    def _stop_listening(self) -> None:
        """Leave the dispatcher; safe to call any number of times."""
        if self._unsubscribe is not None:
            unsubscribe, self._unsubscribe = self._unsubscribe, None
            unsubscribe()

    @callback
    def async_remove(self) -> None:
        """The flow was aborted or removed: stop the timer and the subscription."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None
        self._stop_listening()

    # --- steps -----------------------------------------------------------

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Menu: discover nearby devices or enter one manually."""
        return self.async_show_menu(step_id="user", menu_options=["discover", "manual"])

    async def async_step_discover(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Scan settings."""
        if user_input is not None:
            self._duration = coerce_int(user_input.get("duration")) or DEFAULT_DISCOVER_DURATION
            self._min_rssi = coerce_int(user_input.get("min_rssi"))
            return await self.async_step_listening()
        return self._show_discover()

    @callback
    def _show_discover(self, errors: dict[str, str] | None = None) -> ConfigFlowResult:
        schema = vol.Schema(
            {
                vol.Required("duration", default=self._duration): NumberSelector(
                    NumberSelectorConfig(
                        min=5,
                        max=60,
                        step=1,
                        mode=NumberSelectorMode.SLIDER,
                        unit_of_measurement="s",
                    )
                ),
                vol.Optional("min_rssi"): NumberSelector(
                    NumberSelectorConfig(
                        min=-127,
                        max=0,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="dBm",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="discover", data_schema=schema, errors=errors or {})

    async def async_step_listening(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Progress: collect advertisements for the chosen duration."""
        if self._task is None:
            self._collector = CaptureCollector(MONOTONIC_TIME(), min_rssi=self._min_rssi)
            # Subscribe now (not inside the task) so a task cancelled before it starts
            # still leaves nothing behind; the done callback and async_remove unsubscribe.
            self._unsubscribe = async_get_dispatcher(self.hass).subscribe(self._collector.add)
            self._task = self.hass.async_create_task(asyncio.sleep(self._duration))
            self._task.add_done_callback(lambda _task: self._stop_listening())
        if not self._task.done():
            return self.async_show_progress(
                step_id="listening", progress_action="listening", progress_task=self._task
            )
        self._task = None
        self._stop_listening()
        assert self._collector is not None
        # Devices repeating identical bytes are not dispatched; pick them up from the cache.
        async_merge_cached_adverts(self.hass, self._collector)
        self._candidates = self._collector.candidates()
        return self.async_show_progress_done(next_step_id="pick")

    async def async_step_pick(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose one of the devices heard, or switch to manual entry."""
        if not self._candidates:
            return self._show_discover({"base": "no_devices_found"})
        if user_input is not None:
            if user_input.get("manual"):
                self._prefill = {}
                self._samples = []
                self._suggested = ""
                return await self.async_step_device()
            address = user_input.get(CONF_ADDRESS)
            if address:
                self._select_candidate(address)
                return await self.async_step_device()
            return self._show_pick({"base": "pick_required"})
        return self._show_pick()

    @callback
    def _show_pick(self, errors: dict[str, str] | None = None) -> ConfigFlowResult:
        options = [
            SelectOptionDict(value=c["address"], label=_candidate_label(c))
            for c in self._candidates
        ]
        schema = vol.Schema(
            {
                vol.Optional(CONF_ADDRESS): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
                ),
                vol.Optional("manual", default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="pick", data_schema=schema, errors=errors or {})

    @callback
    def _select_candidate(self, address: str) -> None:
        assert self._collector is not None
        candidate = next((c for c in self._candidates if c["address"] == address), None)
        self._samples = [
            advert.raw
            for advert in self._collector.distinct_adverts(address)
            if advert.raw is not None
        ]
        self._prefill = {
            "name": (candidate or {}).get("name") or address,
            CONF_ADDRESS: address,
        }
        # Only shown as a hint: an address-bound device needs no fingerprint.
        self._suggested = suggest_pattern(self._samples)

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manual entry: the device form without any prefill."""
        self._prefill = {}
        self._samples = []
        self._suggested = ""
        return await self.async_step_device()

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The device form."""
        errors: dict[str, str] = {}
        defaults = self._prefill
        if user_input is not None:
            data, errors = _validated_device(self.hass, user_input)
            if data is not None:
                await self.async_set_unique_id(device_unique_id(data))
                self._abort_if_unique_id_configured()
                title = (
                    str(user_input.get("name") or "").strip()
                    or data[CONF_ADDRESS]
                    or "BLE device"
                )
                return self.async_create_entry(title=title, data=data)
            defaults = user_input
        samples = format_table(self._samples[:MAX_SAMPLES_SHOWN], MAX_SAMPLES_SHOWN)
        return self.async_show_form(
            step_id="device",
            data_schema=device_schema(defaults, with_name=True),
            errors=errors,
            description_placeholders={
                "samples": f"```\n{samples}\n```" if samples else "—",
                "suggested": f"`{self._suggested}`" if self._suggested else "—",
            },
        )


class BleAdvertRulesOptionsFlow(OptionsFlow):
    """Edit the device fields; saving reloads the entry through the update listener."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The device form (without the name)."""
        errors: dict[str, str] = {}
        defaults = device_defaults({**self.config_entry.data, **self.config_entry.options})
        if user_input is not None:
            data, errors = _validated_device(self.hass, user_input)
            if data is not None:
                new_id = device_unique_id(data)
                entry = self.config_entry
                other = None
                if new_id != entry.unique_id:
                    other = self.hass.config_entries.async_entry_for_domain_unique_id(
                        entry.domain, new_id
                    )
                if other is not None and other.entry_id != entry.entry_id:
                    errors = {"base": "already_configured"}
                else:
                    # One update (one reload); the options flow's own save then changes nothing.
                    self.hass.config_entries.async_update_entry(
                        entry, unique_id=new_id, options=data
                    )
                    return self.async_create_entry(data=data)
            defaults = user_input
        return self.async_show_form(
            step_id="init", data_schema=device_schema(defaults), errors=errors
        )
