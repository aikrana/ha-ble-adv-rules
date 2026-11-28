"""Validation of device and matcher form input (pure; no Home Assistant imports)."""
from __future__ import annotations

import hashlib
import math
from collections.abc import Collection, Mapping
from typing import Any

from .ad import normalize_address
from .extract import ByteValueSpec, ExtractError, validate_spec
from .naming import event_type_slug
from .pattern import MATCH_MODES, PatternError, normalize_pattern_text, parse_pattern
from .sources import SourceError, parse_source, source_to_text

EVENT_DEVICE_CLASSES = ("button", "none", "motion")
DEFAULT_DEDUPE_WINDOW = 1.0
MAX_DEDUPE_WINDOW = 10.0

# Every error key the functions of this module can return.
ERROR_KEYS: tuple[str, ...] = (
    "invalid_source",
    "invalid_pattern",
    "invalid_mask",
    "invalid_offset",
    "invalid_mode",
    "invalid_address",
    "invalid_dedupe_window",
    "invalid_event_device_class",
    "address_or_fingerprint_required",
    "invalid_value_spec",
    "value_template_required",
    "invalid_expire_after",
    "name_exists",
    "name_required",
)

# Error keys raised by the Home Assistant config flows themselves (not by this module).
FLOW_ERROR_KEYS: tuple[str, ...] = (
    "invalid_template",
    "invalid_duration",
    "no_devices_found",
    "pick_required",
    "already_configured",
)


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def coerce_int(value: Any) -> int | None:
    """Return an integer for an int, an integral float or a numeric string; else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value == int(value) else None
    if isinstance(value, str) and value.strip():
        try:
            return int(value.strip())
        except ValueError:
            return coerce_int(_to_float(value))
    return None


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def validate_matcher(
    user_input: Mapping[str, Any], prefix: str = "", *, require_pattern: bool = False
) -> tuple[dict | None, dict[str, str]]:
    """Validate matcher fields (``{prefix}source|pattern|mode|offset|mask|template``)."""
    errors: dict[str, str] = {}

    def key(name: str) -> str:
        return f"{prefix}{name}"

    source_text = _text(user_input.get(key("source"))) or "raw"
    try:
        source = source_to_text(parse_source(source_text))
    except SourceError:
        errors[key("source")] = "invalid_source"
        source = "raw"

    pattern_raw = _text(user_input.get(key("pattern")))
    mask_raw = _text(user_input.get(key("mask")))
    pattern = normalize_pattern_text(pattern_raw)
    mask = normalize_pattern_text(mask_raw) or None
    if not pattern and require_pattern:
        errors[key("pattern")] = "invalid_pattern"
    else:
        try:
            parse_pattern(pattern)
        except PatternError:
            errors[key("pattern")] = "invalid_pattern"
        else:
            if mask is not None:
                try:
                    parse_pattern(pattern, mask)
                except PatternError:
                    errors[key("mask")] = "invalid_mask"

    mode = _text(user_input.get(key("mode"))) or "starts_with"
    if mode not in MATCH_MODES:
        errors[key("mode")] = "invalid_mode"

    raw_offset = user_input.get(key("offset"))
    if raw_offset is None or raw_offset == "":
        offset: int | None = 0
    else:
        offset = coerce_int(raw_offset)
    if offset is None or offset < 0:
        errors[key("offset")] = "invalid_offset"

    if errors:
        return None, errors
    return (
        {
            "source": source,
            "pattern": pattern,
            "mode": mode,
            "offset": offset,
            "mask": mask,
            "template": _text(user_input.get(key("template"))) or None,
        },
        {},
    )


def validate_device(user_input: Mapping[str, Any]) -> tuple[dict | None, dict[str, str]]:
    """Validate the device fields; returns the stored device dict or errors."""
    errors: dict[str, str] = {}

    address: str | None = None
    address_raw = _text(user_input.get("address"))
    if address_raw:
        try:
            address = normalize_address(address_raw)
        except ValueError:
            errors["address"] = "invalid_address"

    fingerprint: dict | None = None
    # A fingerprint exists when its pattern or its template is set; an empty pattern
    # then means "any data".
    if normalize_pattern_text(_text(user_input.get("fingerprint_pattern"))) or _text(
        user_input.get("fingerprint_template")
    ):
        fingerprint, matcher_errors = validate_matcher(user_input, "fingerprint_")
        errors.update(matcher_errors)

    window_raw = user_input.get("dedupe_window")
    if window_raw is None or window_raw == "":
        window = DEFAULT_DEDUPE_WINDOW
    else:
        number = _to_float(window_raw)
        if number is None or not 0 <= number <= MAX_DEDUPE_WINDOW:
            errors["dedupe_window"] = "invalid_dedupe_window"
            window = DEFAULT_DEDUPE_WINDOW
        else:
            window = number

    device_class = _text(user_input.get("event_device_class")) or "button"
    if device_class not in EVENT_DEVICE_CLASSES:
        errors["event_device_class"] = "invalid_event_device_class"

    if not errors and address is None and fingerprint is None:
        errors["base"] = "address_or_fingerprint_required"
    if errors:
        return None, errors
    return (
        {
            "address": address,
            "fingerprint": fingerprint,
            "dedupe_window": window,
            "event_device_class": device_class,
        },
        {},
    )


def device_unique_id(data: Mapping[str, Any]) -> str:
    """The normalized address, else a short hash of the fingerprint."""
    address = data.get("address")
    if address:
        return normalize_address(address)
    fp = data.get("fingerprint") or {}
    text = "|".join(
        (
            f"{fp.get('source')}",
            f"{fp.get('pattern')}",
            f"{fp.get('mode')}",
            f"{fp.get('offset')}",
            fp.get("mask") or "",
            fp.get("template") or "",
        )
    )
    return "fp:" + hashlib.sha1(text.encode()).hexdigest()[:12]


def validate_rule_name(
    title: Any, existing_event_types: Collection[str]
) -> tuple[str | None, str | None]:
    """Return ``(event_type, None)`` for a usable rule name, else ``(None, error_key)``."""
    text = _text(title)
    if not text:
        return None, "name_required"
    slug = event_type_slug(text)
    if slug in existing_event_types:
        return None, "name_exists"
    return slug, None


def _number(user_input: Mapping[str, Any], key: str, default: float) -> float | None:
    raw = user_input.get(key)
    if raw is None or raw == "":
        return default
    return _to_float(raw)


def validate_value(user_input: Mapping[str, Any]) -> tuple[dict | None, dict[str, str]]:
    """Validate the sensor value fields; returns the stored sensor data or errors."""
    errors: dict[str, str] = {}
    mode = _text(user_input.get("value_mode")) or "bytes"
    value: dict[str, Any] = {}

    if mode == "template":
        template = _text(user_input.get("value_template"))
        if not template:
            errors["value_template"] = "value_template_required"
        value = {"mode": "template", "template": template}
    elif mode == "bytes":
        source_text = _text(user_input.get("value_source")) or "raw"
        try:
            source = source_to_text(parse_source(source_text))
        except SourceError:
            errors["value_source"] = "invalid_source"
            source = "raw"

        def integer(key: str, default: int | None) -> int | None:
            raw = user_input.get(key)
            if raw is None or raw == "":
                return default
            number = coerce_int(raw)
            if number is None:
                errors[key] = "invalid_value_spec"
            return number

        offset = integer("value_offset", 0)
        length = integer("value_length", 1)
        precision = integer("value_precision", None)
        byte_order = _text(user_input.get("value_byte_order")) or "little"
        scale = _number(user_input, "value_scale", 1.0)
        if scale is None:
            errors["value_scale"] = "invalid_value_spec"
        add = _number(user_input, "value_add", 0.0)
        if add is None:
            errors["value_add"] = "invalid_value_spec"
        signed = user_input.get("value_signed", False)
        signed = signed if isinstance(signed, bool) else _text(signed).lower() in ("true", "1", "yes", "on")

        if not errors:
            try:
                validate_spec(
                    ByteValueSpec(
                        offset=offset, length=length, byte_order=byte_order, signed=signed,
                        scale=scale, add=add, precision=precision,
                    )
                )
            except ExtractError:
                # Point at the offending field.
                if offset < 0:
                    errors["value_offset"] = "invalid_value_spec"
                elif not 1 <= length <= 8:
                    errors["value_length"] = "invalid_value_spec"
                elif byte_order not in ("little", "big"):
                    errors["value_byte_order"] = "invalid_value_spec"
                else:
                    errors["value_precision"] = "invalid_value_spec"
        value = {
            "mode": "bytes", "source": source, "offset": offset, "length": length,
            "byte_order": byte_order, "signed": signed, "scale": scale, "add": add,
            "precision": precision,
        }
    else:
        errors["value_mode"] = "invalid_value_spec"

    expire_raw = user_input.get("expire_after")
    if expire_raw is None or expire_raw == "":
        expire_after: int | None = 0
    else:
        expire_after = coerce_int(expire_raw)
    if expire_after is None or expire_after < 0:
        errors["expire_after"] = "invalid_expire_after"

    if errors:
        return None, errors
    device_class = _text(user_input.get("device_class"))
    state_class = _text(user_input.get("state_class"))
    return (
        {
            "value": value,
            "unit": _text(user_input.get("unit")) or None,
            "device_class": None if device_class in ("", "none") else device_class,
            "state_class": None if state_class in ("", "none") else state_class,
            "expire_after": expire_after,
        },
        {},
    )
