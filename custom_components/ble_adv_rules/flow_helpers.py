"""Schema builders and checks shared by the device flows and the rule subentry flows."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import TemplateError
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)
from homeassistant.helpers.template import Template

from .compat import vol
from .const import (
    CONF_ADDRESS,
    CONF_DEDUPE_WINDOW,
    CONF_EVENT_DEVICE_CLASS,
    CONF_FINGERPRINT,
    DEFAULT_DEDUPE_WINDOW,
    DEFAULT_EVENT_DEVICE_CLASS,
    EVENT_DEVICE_CLASS_OPTIONS,
)
from .engine.pattern import MATCH_MODES

FINGERPRINT_PREFIX = "fingerprint_"
_MATCHER_FIELDS = ("source", "pattern", "mode", "offset", "mask", "template")


def _optional(key: str, defaults: Mapping[str, Any]) -> Any:
    """An optional field whose current value is only a suggestion (the user may clear it)."""
    value = defaults.get(key)
    if value is None:
        return vol.Optional(key)
    return vol.Optional(key, description={"suggested_value": value})


def matcher_schema(
    prefix: str, defaults: Mapping[str, Any], *, with_template: bool = True
) -> dict:
    """Form fields of a matcher: ``{prefix}source|pattern|mode|offset|mask[|template]``."""
    schema: dict = {
        vol.Optional(
            f"{prefix}source", default=defaults.get(f"{prefix}source") or "raw"
        ): TextSelector(),
        _optional(f"{prefix}pattern", defaults): TextSelector(),
        vol.Optional(
            f"{prefix}mode", default=defaults.get(f"{prefix}mode") or MATCH_MODES[0]
        ): SelectSelector(
            SelectSelectorConfig(
                options=list(MATCH_MODES),
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="match_mode",
            )
        ),
        vol.Optional(
            f"{prefix}offset", default=defaults.get(f"{prefix}offset") or 0
        ): NumberSelector(
            NumberSelectorConfig(min=0, max=255, step=1, mode=NumberSelectorMode.BOX)
        ),
        _optional(f"{prefix}mask", defaults): TextSelector(),
    }
    if with_template:
        schema[_optional(f"{prefix}template", defaults)] = TextSelector(
            TextSelectorConfig(multiline=True)
        )
    return schema


def device_schema(defaults: Mapping[str, Any], *, with_name: bool = False) -> vol.Schema:
    """The device form; the name is only asked when the device is created."""
    schema: dict = {}
    if with_name:
        schema[vol.Required("name", default=defaults.get("name") or "")] = TextSelector()
    schema[_optional(CONF_ADDRESS, defaults)] = TextSelector()
    schema.update(matcher_schema(FINGERPRINT_PREFIX, defaults))
    window = defaults.get(CONF_DEDUPE_WINDOW)
    schema[
        vol.Optional(
            CONF_DEDUPE_WINDOW,
            default=DEFAULT_DEDUPE_WINDOW if window is None else window,
        )
    ] = NumberSelector(
        NumberSelectorConfig(
            min=0,
            max=10,
            step=0.1,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )
    )
    schema[
        vol.Optional(
            CONF_EVENT_DEVICE_CLASS,
            default=defaults.get(CONF_EVENT_DEVICE_CLASS) or DEFAULT_EVENT_DEVICE_CLASS,
        )
    ] = SelectSelector(
        SelectSelectorConfig(
            options=list(EVENT_DEVICE_CLASS_OPTIONS),
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="event_device_class",
        )
    )
    return vol.Schema(schema)


def flatten_matcher(matcher: Mapping[str, Any] | None, prefix: str) -> dict[str, Any]:
    """Stored matcher -> prefixed form defaults."""
    if not matcher:
        return {}
    return {f"{prefix}{name}": matcher.get(name) for name in _MATCHER_FIELDS}


def device_defaults(config: Mapping[str, Any]) -> dict[str, Any]:
    """Stored device data -> form defaults (the fingerprint dict is flattened)."""
    defaults = {
        key: config.get(key)
        for key in (CONF_ADDRESS, CONF_DEDUPE_WINDOW, CONF_EVENT_DEVICE_CLASS)
    }
    defaults.update(flatten_matcher(config.get(CONF_FINGERPRINT), FINGERPRINT_PREFIX))
    return defaults


def template_errors(
    hass: HomeAssistant, matcher: Mapping[str, Any] | None, prefix: str = ""
) -> dict[str, str]:
    """``invalid_template`` on ``{prefix}template`` when the matcher template does not compile."""
    text = matcher.get("template") if matcher else None
    if not text:
        return {}
    try:
        Template(text, hass).ensure_valid()
    except TemplateError:
        return {f"{prefix}template": "invalid_template"}
    return {}
