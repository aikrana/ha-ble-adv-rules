"""Subentry flows that add and reconfigure event rules and sensor rules of a device."""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntryState,
    ConfigSubentry,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.components.bluetooth import MONOTONIC_TIME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .compat import vol
from .const import (
    RULE_DEVICE_CLASS,
    RULE_EVENT_TYPE,
    RULE_EXPIRE_AFTER,
    RULE_MATCHER,
    RULE_STATE_CLASS,
    RULE_UNIT,
    RULE_VALUE,
    SUBENTRY_EVENT_RULE,
)
from .engine.capture import CaptureCollector, format_table
from .engine.model import Advert
from .engine.pattern import format_hex, suggest_pattern
from .engine.sources import SourceError, parse_source, resolve
from .engine.validate import coerce_int, validate_matcher, validate_rule_name, validate_value
from .flow_helpers import _optional, flatten_matcher, matcher_schema, template_errors
from .rules import compile_matcher, compile_sensor_rule

DEFAULT_LISTEN_DURATION = 15
MIN_LISTEN_DURATION = 5
MAX_LISTEN_DURATION = 60
MAX_SAMPLES_SHOWN = 10

BYTE_ORDERS = ("little", "big")
VALUE_MODES = ("bytes", "template")
STATE_CLASS_OPTIONS = ["measurement", "total", "total_increasing", "none"]
# Numeric device classes only: date, timestamp and enum need non-numeric states.
_NON_NUMERIC_CLASSES = frozenset(
    {SensorDeviceClass.DATE, SensorDeviceClass.TIMESTAMP, SensorDeviceClass.ENUM}
)
DEVICE_CLASS_OPTIONS = ["none"] + sorted(
    device_class.value
    for device_class in SensorDeviceClass
    if device_class not in _NON_NUMERIC_CLASSES
)


def _fenced(text: str) -> str:
    return f"```\n{text}\n```" if text else "—"


def _value_defaults(data: Mapping[str, Any]) -> dict[str, Any]:
    """Stored sensor data -> form defaults (the value dict gets ``value_`` prefixes)."""
    defaults: dict[str, Any] = {
        "unit": data.get(RULE_UNIT),
        "device_class": data.get(RULE_DEVICE_CLASS) or "none",
        "state_class": data.get(RULE_STATE_CLASS) or "none",
        "expire_after": data.get(RULE_EXPIRE_AFTER) or 0,
    }
    for key, value in (data.get(RULE_VALUE) or {}).items():
        defaults[f"value_{key}"] = value
    return defaults


class _RuleSubentryFlow(ConfigSubentryFlow):
    """Shared plumbing: listen, rule form, preview, save."""

    def __init__(self) -> None:
        self._duration = DEFAULT_LISTEN_DURATION
        self._collector: CaptureCollector | None = None
        self._unsubscribe: Callable[[], None] | None = None
        self._task: asyncio.Task[None] | None = None
        self._adverts: list[Advert] = []
        self._rule_input: dict[str, Any] = {}
        self._value_input: dict[str, Any] = {}
        self._rule: dict[str, Any] = {}
        self._value: dict[str, Any] = {}
        self._existing: ConfigSubentry | None = None

    # --- hooks for the two rule types --------------------------------------

    def _validate_rule(self, user_input: dict[str, Any]) -> dict[str, str]:
        raise NotImplementedError

    def _stored_data(self) -> dict[str, Any]:
        raise NotImplementedError

    def _preview_lines(self) -> list[str]:
        raise NotImplementedError

    def _stored_defaults(self, subentry: ConfigSubentry) -> None:
        raise NotImplementedError

    def _placeholders(self, source: str) -> dict[str, str]:
        payloads = self._payloads(source)
        suggested = suggest_pattern(payloads)
        return {
            "samples": _fenced(format_table(payloads, MAX_SAMPLES_SHOWN)),
            "suggested": f"`{suggested}`" if suggested else "—",
        }

    async def _after_rule(self) -> SubentryFlowResult:
        return await self._preview_or_save()

    # --- listening plumbing --------------------------------------------------

    @callback
    def _stop_listening(self) -> None:
        """Leave the device runtime; safe to call any number of times."""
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

    # --- entry points ---------------------------------------------------------

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Menu: listen to the device first, or fill the rule in by hand."""
        return self.async_show_menu(step_id="user", menu_options=["listen", "manual"])

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """No capture: the rule form without samples."""
        self._adverts = []
        return await self.async_step_rule()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Edit an existing rule: the same forms, prefilled."""
        self._existing = self._get_reconfigure_subentry()
        self._adverts = []
        self._stored_defaults(self._existing)
        return await self.async_step_rule()

    # --- listen ---------------------------------------------------------------

    def _runtime(self) -> Any | None:
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return None
        return getattr(entry, "runtime_data", None)

    async def async_step_listen(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Capture settings; the device must be loaded to be heard."""
        if self._runtime() is None:
            return self.async_abort(reason="device_not_loaded")
        errors: dict[str, str] = {}
        if user_input is not None:
            duration = coerce_int(user_input.get("duration"))
            if duration is None or not MIN_LISTEN_DURATION <= duration <= MAX_LISTEN_DURATION:
                errors["duration"] = "invalid_duration"
            else:
                self._duration = duration
                return await self.async_step_listening()
        schema = vol.Schema(
            {
                vol.Required("duration", default=self._duration): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_LISTEN_DURATION,
                        max=MAX_LISTEN_DURATION,
                        step=1,
                        mode=NumberSelectorMode.SLIDER,
                        unit_of_measurement="s",
                    )
                )
            }
        )
        return self.async_show_form(step_id="listen", data_schema=schema, errors=errors)

    async def async_step_listening(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Progress: collect this device's accepted advertisements."""
        if self._task is None:
            runtime = self._runtime()
            if runtime is None:
                return self.async_abort(reason="device_not_loaded")
            self._collector = CaptureCollector(MONOTONIC_TIME(), address=None)
            # Subscribe now (not inside the task) so a task cancelled before it starts
            # still leaves nothing behind; the done callback and async_remove unsubscribe.
            self._unsubscribe = runtime.add_capture(self._collector)
            self._task = self.hass.async_create_task(asyncio.sleep(self._duration))
            self._task.add_done_callback(lambda _task: self._stop_listening())
        if not self._task.done():
            return self.async_show_progress(
                step_id="listening", progress_action="listening", progress_task=self._task
            )
        self._task = None
        self._stop_listening()
        assert self._collector is not None
        # Identical repeats are not dispatched on every version: add the cached packet.
        runtime = self._runtime()
        if runtime is not None:
            runtime.async_merge_last_service_info(self._collector)
        self._adverts = [
            advert
            for candidate in self._collector.candidates()
            for advert in self._collector.distinct_adverts(candidate["address"])
        ]
        return self.async_show_progress_done(next_step_id="rule")

    # --- rule form ----------------------------------------------------------------

    def _payloads(self, source_text: str) -> list[bytes]:
        """Distinct payloads of the chosen source among the captured advertisements."""
        try:
            source = parse_source(source_text or "raw")
        except SourceError:
            source = parse_source("raw")
        seen: list[bytes] = []
        for advert in self._adverts:
            data = resolve(source, advert)
            if data is not None and data not in seen:
                seen.append(data)
            if len(seen) >= MAX_SAMPLES_SHOWN:
                break
        return seen

    def _rule_schema(self, defaults: Mapping[str, Any]) -> vol.Schema:
        schema: dict = {vol.Required("name", default=defaults.get("name") or ""): TextSelector()}
        schema.update(matcher_schema("", defaults))
        return vol.Schema(schema)

    async def async_step_rule(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Name and matcher."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._rule_input = dict(user_input)
            errors = self._validate_rule(self._rule_input)
            if not errors:
                return await self._after_rule()
        return self.async_show_form(
            step_id="rule",
            data_schema=self._rule_schema(self._rule_input),
            errors=errors,
            description_placeholders=self._placeholders(
                str(self._rule_input.get("source") or "raw")
            ),
        )

    def _validate_matcher_fields(
        self, user_input: Mapping[str, Any], *, required: bool
    ) -> tuple[dict | None, dict[str, str]]:
        """Matcher fields plus their template; ``required`` demands a pattern or template."""
        has_template = bool(str(user_input.get("template") or "").strip())
        matcher, errors = validate_matcher(
            user_input, require_pattern=required and not has_template
        )
        if matcher is not None:
            errors = template_errors(self.hass, matcher)
            if errors:
                matcher = None
        return matcher, errors

    # --- preview and save --------------------------------------------------------

    async def _preview_or_save(self) -> SubentryFlowResult:
        if not self._adverts:
            return await self.async_step_save()
        return await self.async_step_preview()

    async def async_step_preview(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """What the rule does with the captured advertisements; then save or edit."""
        return self.async_show_menu(
            step_id="preview",
            menu_options=["save", "edit"],
            description_placeholders={"results": _fenced("\n".join(self._preview_lines()))},
        )

    async def async_step_edit(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Back to the rule form with what was entered."""
        return await self.async_step_rule()

    async def async_step_save(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Create the subentry, or update the one being reconfigured."""
        data = self._stored_data()
        title = self._rule["title"]
        if self.source == SOURCE_RECONFIGURE:
            assert self._existing is not None
            # The entry's update listener reloads the entry.
            return self.async_update_and_abort(
                self._get_entry(), self._existing, title=title, data=data
            )
        return self.async_create_entry(
            title=title, data=data, unique_id=self._rule.get("unique_id")
        )

    @staticmethod
    def _sample_label(advert: Advert, index: int) -> str:
        raw = format_hex(advert.raw) if advert.raw is not None else "—"
        return f"{index:>2}  {raw}"


class EventRuleSubentryFlow(_RuleSubentryFlow):
    """Add or reconfigure an event rule (a button press or similar trigger)."""

    def _stored_defaults(self, subentry: ConfigSubentry) -> None:
        self._rule_input = {
            "name": subentry.title,
            **flatten_matcher(subentry.data.get(RULE_MATCHER), ""),
        }

    def _other_event_types(self) -> set[str]:
        entry = self._get_entry()
        own = self._existing.subentry_id if self._existing is not None else None
        return {
            str(sub.data.get(RULE_EVENT_TYPE))
            for sub in entry.subentries.values()
            if sub.subentry_type == SUBENTRY_EVENT_RULE and sub.subentry_id != own
        }

    def _placeholders(self, source: str) -> dict[str, str]:
        placeholders = super()._placeholders(source)
        event_type = (
            self._existing.data.get(RULE_EVENT_TYPE) if self._existing is not None else None
        )
        placeholders["event_type"] = f"`{event_type}`" if event_type else "—"
        return placeholders

    def _validate_rule(self, user_input: dict[str, Any]) -> dict[str, str]:
        errors: dict[str, str] = {}
        title = str(user_input.get("name") or "").strip()
        if self._existing is None:
            event_type, name_error = validate_rule_name(title, self._other_event_types())
        else:
            # Reconfigure: the event type is frozen, only an empty title is refused.
            event_type = str(self._existing.data[RULE_EVENT_TYPE])
            _slug, name_error = validate_rule_name(title, set())
        if name_error:
            errors["name"] = name_error
        matcher, matcher_errors = self._validate_matcher_fields(user_input, required=True)
        errors.update(matcher_errors)
        if errors or matcher is None:
            return errors
        self._rule = {
            "title": title,
            "event_type": event_type,
            "unique_id": event_type,
            "matcher": matcher,
        }
        return {}

    def _stored_data(self) -> dict[str, Any]:
        return {RULE_EVENT_TYPE: self._rule["event_type"], RULE_MATCHER: self._rule["matcher"]}

    def _preview_lines(self) -> list[str]:
        adverts = self._adverts[:MAX_SAMPLES_SHOWN]
        try:
            matcher = compile_matcher(self.hass, self._rule["matcher"], self._rule["title"])
        except Exception:  # noqa: BLE001 - the preview must never break the flow
            return [f"{self._sample_label(a, i)}  —" for i, a in enumerate(adverts, 1)]
        return [
            f"{self._sample_label(advert, index)}  "
            f"{'match' if matcher.matches(advert) else 'no match'}"
            for index, advert in enumerate(adverts, 1)
        ]


class SensorRuleSubentryFlow(_RuleSubentryFlow):
    """Add or reconfigure a sensor rule (a value taken from the advertisement)."""

    def _stored_defaults(self, subentry: ConfigSubentry) -> None:
        self._rule_input = {
            "name": subentry.title,
            **flatten_matcher(subentry.data.get(RULE_MATCHER), ""),
        }
        self._value_input = _value_defaults(subentry.data)

    def _validate_rule(self, user_input: dict[str, Any]) -> dict[str, str]:
        errors: dict[str, str] = {}
        title = str(user_input.get("name") or "").strip()
        _slug, name_error = validate_rule_name(title, set())
        if name_error:
            errors["name"] = name_error
        matcher, matcher_errors = self._validate_matcher_fields(user_input, required=False)
        errors.update(matcher_errors)
        if errors or matcher is None:
            return errors
        # A matcher is optional: nothing set means every advertisement. A non-raw source, an
        # offset or a mask still counts (an empty pattern then means "any data from that source").
        has_condition = bool(
            matcher["pattern"]
            or matcher["template"]
            or matcher["mask"]
            or matcher["offset"]
            or matcher["source"] != "raw"
        )
        self._rule = {"title": title, "matcher": matcher if has_condition else None}
        return {}

    async def _after_rule(self) -> SubentryFlowResult:
        if not self._value_input.get("value_source"):
            # Read the value from the same source the matcher looks at (and show its samples).
            matcher = self._rule["matcher"]
            self._value_input["value_source"] = matcher["source"] if matcher else "raw"
        return await self.async_step_value()

    def _value_schema(self, defaults: Mapping[str, Any]) -> vol.Schema:
        def default(key: str, fallback: Any) -> Any:
            value = defaults.get(key)
            return fallback if value is None or value == "" else value

        any_number = NumberSelectorConfig(step="any", mode=NumberSelectorMode.BOX)
        return vol.Schema(
            {
                vol.Optional("value_mode", default=default("value_mode", "bytes")): SelectSelector(
                    SelectSelectorConfig(
                        options=list(VALUE_MODES),
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="value_mode",
                    )
                ),
                vol.Optional(
                    "value_source", default=default("value_source", "raw")
                ): TextSelector(),
                vol.Optional(
                    "value_offset", default=default("value_offset", 0)
                ): NumberSelector(
                    NumberSelectorConfig(min=0, max=255, step=1, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(
                    "value_length", default=default("value_length", 1)
                ): NumberSelector(
                    NumberSelectorConfig(min=1, max=8, step=1, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(
                    "value_byte_order", default=default("value_byte_order", "little")
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=list(BYTE_ORDERS),
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="byte_order",
                    )
                ),
                vol.Optional(
                    "value_signed", default=bool(defaults.get("value_signed", False))
                ): BooleanSelector(),
                vol.Optional("value_scale", default=default("value_scale", 1)): NumberSelector(
                    any_number
                ),
                vol.Optional("value_add", default=default("value_add", 0)): NumberSelector(
                    any_number
                ),
                _optional("value_precision", defaults): NumberSelector(
                    NumberSelectorConfig(min=0, max=6, step=1, mode=NumberSelectorMode.BOX)
                ),
                _optional("value_template", defaults): TextSelector(
                    TextSelectorConfig(multiline=True)
                ),
                _optional("unit", defaults): TextSelector(),
                vol.Optional(
                    "device_class", default=default("device_class", "none")
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=DEVICE_CLASS_OPTIONS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="sensor_device_class",
                    )
                ),
                vol.Optional(
                    "state_class", default=default("state_class", "none")
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=STATE_CLASS_OPTIONS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="state_class",
                    )
                ),
                vol.Optional(
                    "expire_after", default=default("expire_after", 0)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                    )
                ),
            }
        )

    async def async_step_value(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """How the sensor value is read, and the sensor's unit and classes."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._value_input = dict(user_input)
            data, errors = validate_value(user_input)
            if data is not None and data["value"]["mode"] == "template":
                errors = template_errors(
                    self.hass, {"template": data["value"]["template"]}, "value_"
                )
            if not errors and data is not None:
                self._value = data
                return await self._preview_or_save()
        return self.async_show_form(
            step_id="value",
            data_schema=self._value_schema(self._value_input),
            errors=errors,
            description_placeholders=self._placeholders(
                str(self._value_input.get("value_source") or "raw")
            ),
        )

    def _stored_data(self) -> dict[str, Any]:
        return {RULE_MATCHER: self._rule["matcher"], **self._value}

    def _preview_lines(self) -> list[str]:
        adverts = self._adverts[:MAX_SAMPLES_SHOWN]
        try:
            rule = compile_sensor_rule(self.hass, self._rule["title"], self._stored_data())
        except Exception:  # noqa: BLE001 - the preview must never break the flow
            return [f"{self._sample_label(a, i)}  —" for i, a in enumerate(adverts, 1)]
        lines = []
        for index, advert in enumerate(adverts, 1):
            value = None
            if rule.matcher is None or rule.matcher.matches(advert):
                value = rule.value(advert)
            shown = "—" if value is None else value
            lines.append(f"{self._sample_label(advert, index)}  {shown}")
        return lines
