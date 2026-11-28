"""Constants for BLE Adv Rules."""
from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "ble_adv_rules"
PLATFORMS = [Platform.EVENT, Platform.SENSOR]

# Device (config entry) data.
CONF_ADDRESS = "address"
CONF_FINGERPRINT = "fingerprint"
CONF_DEDUPE_WINDOW = "dedupe_window"
CONF_EVENT_DEVICE_CLASS = "event_device_class"

DEFAULT_DEDUPE_WINDOW = 1.0
DEFAULT_EVENT_DEVICE_CLASS = "button"
EVENT_DEVICE_CLASS_OPTIONS = ["button", "none", "motion"]

# Subentry types.
SUBENTRY_EVENT_RULE = "event_rule"
SUBENTRY_SENSOR_RULE = "sensor_rule"

# Matcher keys.
MATCHER_SOURCE = "source"
MATCHER_PATTERN = "pattern"
MATCHER_MODE = "mode"
MATCHER_OFFSET = "offset"
MATCHER_MASK = "mask"
MATCHER_TEMPLATE = "template"

# Rule keys.
RULE_EVENT_TYPE = "event_type"
RULE_MATCHER = "matcher"
RULE_VALUE = "value"
RULE_UNIT = "unit"
RULE_DEVICE_CLASS = "device_class"
RULE_STATE_CLASS = "state_class"
RULE_EXPIRE_AFTER = "expire_after"

# Sensor value keys (the stored `value` dict).
VALUE_MODE = "mode"
VALUE_SOURCE = "source"
VALUE_OFFSET = "offset"
VALUE_LENGTH = "length"
VALUE_BYTE_ORDER = "byte_order"
VALUE_SIGNED = "signed"
VALUE_SCALE = "scale"
VALUE_ADD = "add"
VALUE_PRECISION = "precision"
VALUE_TEMPLATE = "template"

VALUE_MODE_BYTES = "bytes"
VALUE_MODE_TEMPLATE = "template"

# An unchanged sensor value is written at most once per this many seconds.
SENSOR_MIN_WRITE_INTERVAL = 60
# A failing template is logged at most once per this many seconds per rule.
TEMPLATE_ERROR_LOG_INTERVAL = 60
# Distinct signatures remembered for duplicate suppression and sensor liveness.
DEDUPE_CACHE_SIZE = 16
# Accepted advertisements kept per device for diagnostics / rule listening.
HISTORY_SIZE = 20
# Seconds between looks at the cached advertisement (change-driven path only).
RECHECK_INTERVAL = 30
# Seconds after start within which the first live packet may be the remembered press repeating.
FIRST_LIVE_MIN_SPAN = 10.0
