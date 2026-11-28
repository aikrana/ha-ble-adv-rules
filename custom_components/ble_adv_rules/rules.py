"""Compiled rules: matchers, event rules and sensor rules."""
from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from .const import (
    MATCHER_MASK,
    MATCHER_MODE,
    MATCHER_OFFSET,
    MATCHER_PATTERN,
    MATCHER_SOURCE,
    MATCHER_TEMPLATE,
    RULE_DEVICE_CLASS,
    RULE_EVENT_TYPE,
    RULE_EXPIRE_AFTER,
    RULE_MATCHER,
    RULE_STATE_CLASS,
    RULE_UNIT,
    RULE_VALUE,
    SUBENTRY_EVENT_RULE,
    SUBENTRY_SENSOR_RULE,
    TEMPLATE_ERROR_LOG_INTERVAL,
    VALUE_ADD,
    VALUE_BYTE_ORDER,
    VALUE_LENGTH,
    VALUE_MODE,
    VALUE_MODE_BYTES,
    VALUE_MODE_TEMPLATE,
    VALUE_OFFSET,
    VALUE_PRECISION,
    VALUE_SCALE,
    VALUE_SIGNED,
    VALUE_SOURCE,
    VALUE_TEMPLATE,
)
from .engine.extract import ByteValueSpec, extract_value, validate_spec
from .engine.model import Advert
from .engine.naming import coerce_bool
from .engine.pattern import MATCH_MODES, Pattern, PatternError, parse_pattern, pattern_matches
from .engine.sources import Source, parse_source, resolve

_LOGGER = logging.getLogger(__name__)


def template_variables(advert: Advert, data: bytes | None) -> dict[str, Any]:
    """Variables exposed to templates (spec section 8.5)."""
    return {
        "raw": list(advert.raw) if advert.raw is not None else None,
        "data": list(data) if data is not None else None,
        "hex": advert.raw.hex() if advert.raw is not None else "",
        "manufacturer": {key: list(value) for key, value in advert.manufacturer.items()},
        "service_data": {key: list(value) for key, value in advert.service_data.items()},
        "service_uuids": list(advert.service_uuids),
        "name": advert.name,
        "address": advert.address,
        "rssi": advert.rssi,
        "source": advert.source,
    }


class _TemplateRunner:
    """Render a compiled template; log failures at most once per interval.

    Rendering is strict: an undefined variable raises instead of Home Assistant logging a
    warning on every render, so every failure goes through the throttle below.
    """

    def __init__(self, template: Template, label: str) -> None:
        self._template = template
        self._label = label
        self._last_log: float | None = None

    def render(self, variables: dict[str, Any], *, parse_result: bool) -> tuple[bool, Any]:
        """Return (ok, result); never raises."""
        try:
            return True, self._template.async_render(
                variables, parse_result=parse_result, strict=True
            )
        except Exception as err:  # noqa: BLE001 - a template must never break the callback
            now = time.monotonic()
            if self._last_log is None or now - self._last_log >= TEMPLATE_ERROR_LOG_INTERVAL:
                self._last_log = now
                _LOGGER.warning("Template error in rule %s: %s", self._label, err)
            return False, None


def _to_int(value: Any, default: int = 0) -> int:
    # Number selectors can deliver floats; slices must only ever see ints.
    if value is None or value == "":
        return default
    return int(value)


def _to_float(value: Any, default: float) -> float:
    if value is None or value == "":
        return default
    return float(value)


def _compile_template(hass: HomeAssistant, text: Any) -> Template | None:
    if not isinstance(text, str) or not text.strip():
        return None
    template = Template(text, hass)
    template.ensure_valid()
    return template


@dataclass
class CompiledMatcher:
    source: Source
    pattern: Pattern
    mode: str
    offset: int
    template: Template | None = None
    label: str = "matcher"
    _runner: _TemplateRunner | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.mode not in MATCH_MODES:
            raise PatternError(f"unknown match mode: {self.mode}")
        if self.template is not None:
            self._runner = _TemplateRunner(self.template, self.label)

    def data(self, advert: Advert) -> bytes | None:
        """The bytes of this matcher's source in the advertisement, if present."""
        return resolve(self.source, advert)

    def matches(self, advert: Advert) -> bool:
        data = self.data(advert)
        if data is None:
            return False
        if not pattern_matches(self.pattern, data, self.mode, self.offset):
            return False
        if self._runner is None:
            return True
        ok, result = self._runner.render(template_variables(advert, data), parse_result=False)
        return ok and coerce_bool(result)


@dataclass
class EventRule:
    subentry_id: str
    title: str
    event_type: str
    matcher: CompiledMatcher


@dataclass
class SensorRule:
    subentry_id: str
    title: str
    matcher: CompiledMatcher | None
    value_spec: ByteValueSpec | None
    value_source: Source | None
    value_template: Template | None
    unit: str | None
    device_class: str | None
    state_class: str | None
    expire_after: int
    _runner: _TemplateRunner | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.value_template is not None:
            self._runner = _TemplateRunner(self.value_template, self.title)

    def value(self, advert: Advert) -> int | float | str | None:
        """Extract this rule's value from an advertisement (None when unavailable)."""
        if self._runner is not None:
            data = self.matcher.data(advert) if self.matcher is not None else None
            ok, result = self._runner.render(
                template_variables(advert, data), parse_result=True
            )
            if not ok or result is None or isinstance(result, bool):
                return None
            if isinstance(result, (int, float)):
                return result
            text = str(result).strip()
            if text.lower() in ("", "none", "unknown", "unavailable"):
                return None
            return text
        if self.value_spec is None or self.value_source is None:
            return None
        data = resolve(self.value_source, advert)
        if data is None:
            return None
        return extract_value(self.value_spec, data)


def compile_matcher(
    hass: HomeAssistant, data: Mapping[str, Any], label: str = "matcher"
) -> CompiledMatcher:
    """Compile a stored matcher dict; raises ValueError/TypeError/TemplateError if invalid."""
    mask = data.get(MATCHER_MASK)
    return CompiledMatcher(
        source=parse_source(str(data[MATCHER_SOURCE])),
        pattern=parse_pattern(str(data.get(MATCHER_PATTERN) or ""), str(mask) if mask else None),
        mode=str(data.get(MATCHER_MODE) or "starts_with"),
        offset=_to_int(data.get(MATCHER_OFFSET)),
        template=_compile_template(hass, data.get(MATCHER_TEMPLATE)),
        label=label,
    )


def _compile_sensor(
    hass: HomeAssistant, subentry_id: str, title: str, data: Mapping[str, Any]
) -> SensorRule:
    matcher_data = data.get(RULE_MATCHER)
    matcher = compile_matcher(hass, matcher_data, title) if matcher_data else None
    value = data[RULE_VALUE]
    spec: ByteValueSpec | None = None
    value_source: Source | None = None
    value_template: Template | None = None
    if value.get(VALUE_MODE) == VALUE_MODE_TEMPLATE:
        value_template = _compile_template(hass, value.get(VALUE_TEMPLATE))
        if value_template is None:
            raise ValueError("empty value template")
    elif value.get(VALUE_MODE) == VALUE_MODE_BYTES:
        value_source = parse_source(str(value[VALUE_SOURCE]))
        precision = value.get(VALUE_PRECISION)
        spec = ByteValueSpec(
            offset=_to_int(value.get(VALUE_OFFSET)),
            length=_to_int(value.get(VALUE_LENGTH), 1),
            byte_order=str(value.get(VALUE_BYTE_ORDER) or "little"),
            signed=bool(value.get(VALUE_SIGNED, False)),
            scale=_to_float(value.get(VALUE_SCALE), 1.0),
            add=_to_float(value.get(VALUE_ADD), 0.0),
            precision=None if precision is None or precision == "" else int(precision),
        )
        validate_spec(spec)
    else:
        raise ValueError(f"unknown value mode: {value.get(VALUE_MODE)!r}")
    return SensorRule(
        subentry_id=subentry_id,
        title=title,
        matcher=matcher,
        value_spec=spec,
        value_source=value_source,
        value_template=value_template,
        unit=data.get(RULE_UNIT) or None,
        device_class=data.get(RULE_DEVICE_CLASS) or None,
        state_class=data.get(RULE_STATE_CLASS) or None,
        expire_after=max(0, _to_int(data.get(RULE_EXPIRE_AFTER))),
    )


def compile_sensor_rule(
    hass: HomeAssistant, title: str, data: Mapping[str, Any]
) -> SensorRule:
    """Compile one sensor rule from its stored data (used by the flow preview)."""
    return _compile_sensor(hass, "", title, data)


def compile_rules(
    hass: HomeAssistant, entry: ConfigEntry
) -> tuple[list[EventRule], list[SensorRule]]:
    """Compile every rule subentry (in subentry order); a broken rule is logged and skipped."""
    events: list[EventRule] = []
    sensors: list[SensorRule] = []
    for subentry in entry.subentries.values():
        try:
            if subentry.subentry_type == SUBENTRY_EVENT_RULE:
                events.append(
                    EventRule(
                        subentry_id=subentry.subentry_id,
                        title=subentry.title,
                        event_type=str(subentry.data[RULE_EVENT_TYPE]),
                        matcher=compile_matcher(hass, subentry.data[RULE_MATCHER], subentry.title),
                    )
                )
            elif subentry.subentry_type == SUBENTRY_SENSOR_RULE:
                sensors.append(
                    _compile_sensor(hass, subentry.subentry_id, subentry.title, subentry.data)
                )
        except Exception as err:  # noqa: BLE001 - skip one bad rule, keep the others
            _LOGGER.error("Skipping rule %r of %s: %s", subentry.title, entry.title, err)
    return events, sensors
