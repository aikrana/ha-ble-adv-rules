import _engine_path  # noqa: F401

import hashlib
import unittest

from engine.validate import (
    ERROR_KEYS,
    FLOW_ERROR_KEYS,
    device_unique_id,
    validate_device,
    validate_matcher,
    validate_rule_name,
    validate_value,
)

FP = "fingerprint_"


class ValidateMatcherTests(unittest.TestCase):
    def test_defaults_and_normalisation(self):
        data, errors = validate_matcher({"pattern": "FFFF EE1B", "mode": "contains"})
        self.assertEqual(errors, {})
        self.assertEqual(
            data,
            {"source": "raw", "pattern": "ffffee1b", "mode": "contains", "offset": 0,
             "mask": None, "template": None},
        )

    def test_prefix_and_fields(self):
        data, errors = validate_matcher(
            {
                FP + "source": "manufacturer:76",
                FP + "pattern": "10??",
                FP + "mask": "ff0f",
                FP + "offset": 2.0,
                FP + "template": "  {{ raw }}  ",
            },
            FP,
        )
        self.assertEqual(errors, {})
        self.assertEqual(data["source"], "manufacturer:0x004c")
        self.assertEqual(data["mask"], "ff0f")
        self.assertEqual(data["offset"], 2)
        self.assertIsInstance(data["offset"], int)
        self.assertEqual(data["template"], "{{ raw }}")

    def test_errors(self):
        for fields, expected in (
            ({"pattern": "zz"}, {"pattern": "invalid_pattern"}),
            ({"pattern": "aabb", "mask": "ff"}, {"mask": "invalid_mask"}),
            ({"pattern": "aa", "mask": "zz"}, {"mask": "invalid_mask"}),
            ({"pattern": "aa", "source": "manufacturer:x"}, {"source": "invalid_source"}),
            ({"pattern": "aa", "offset": -1}, {"offset": "invalid_offset"}),
            ({"pattern": "aa", "offset": 1.5}, {"offset": "invalid_offset"}),
            ({"pattern": "aa", "offset": "x"}, {"offset": "invalid_offset"}),
            ({"pattern": "aa", "mode": "regex"}, {"mode": "invalid_mode"}),
        ):
            with self.subTest(fields=fields):
                data, errors = validate_matcher(fields)
                self.assertIsNone(data)
                self.assertEqual(errors, expected)

    def test_require_pattern(self):
        data, errors = validate_matcher({}, require_pattern=True)
        self.assertIsNone(data)
        self.assertEqual(errors, {"pattern": "invalid_pattern"})
        data, errors = validate_matcher({})
        self.assertEqual(errors, {})
        self.assertEqual(data["pattern"], "")


class ValidateDeviceTests(unittest.TestCase):
    def test_address_only(self):
        data, errors = validate_device({"address": "aa-bb-cc-00-00-01"})
        self.assertEqual(errors, {})
        self.assertEqual(data["address"], "AA:BB:CC:00:00:01")
        self.assertIsNone(data["fingerprint"])
        self.assertEqual(data["dedupe_window"], 1.0)
        self.assertEqual(data["event_device_class"], "button")

    def test_nothing(self):
        data, errors = validate_device({})
        self.assertIsNone(data)
        self.assertEqual(errors, {"base": "address_or_fingerprint_required"})

    def test_fingerprint_only(self):
        data, errors = validate_device({FP + "pattern": "FFFF EE1B"})
        self.assertEqual(errors, {})
        self.assertIsNone(data["address"])
        self.assertEqual(data["fingerprint"]["pattern"], "ffffee1b")
        self.assertEqual(data["fingerprint"]["mode"], "starts_with")

    def test_errors(self):
        for fields, expected in (
            ({"address": "zz"}, {"address": "invalid_address"}),
            ({FP + "pattern": "zz"}, {FP + "pattern": "invalid_pattern"}),
            ({"address": "AA:BB:CC:00:00:01", FP + "pattern": "aabb", FP + "mask": "ff"},
             {FP + "mask": "invalid_mask"}),
            ({"address": "AA:BB:CC:00:00:01", FP + "pattern": "aa", FP + "source": "manufacturer:x"},
             {FP + "source": "invalid_source"}),
            ({"address": "AA:BB:CC:00:00:01", "dedupe_window": 11},
             {"dedupe_window": "invalid_dedupe_window"}),
            ({"address": "AA:BB:CC:00:00:01", "dedupe_window": -0.5},
             {"dedupe_window": "invalid_dedupe_window"}),
            ({"address": "AA:BB:CC:00:00:01", "event_device_class": "light"},
             {"event_device_class": "invalid_event_device_class"}),
        ):
            with self.subTest(fields=fields):
                data, errors = validate_device(fields)
                self.assertIsNone(data)
                self.assertEqual(errors, expected)

    def test_dedupe_bounds_and_empty_fingerprint(self):
        data, errors = validate_device(
            {"address": "AA:BB:CC:00:00:01", "dedupe_window": 10, FP + "pattern": "  ", FP + "mask": "ff"}
        )
        self.assertEqual(errors, {})
        self.assertEqual(data["dedupe_window"], 10.0)
        self.assertIsNone(data["fingerprint"])

    def test_template_only_fingerprint(self):
        data, errors = validate_device({FP + "template": "{{ true }}"})
        self.assertEqual(errors, {})
        self.assertIsNone(data["address"])
        self.assertEqual(data["fingerprint"]["pattern"], "")
        self.assertEqual(data["fingerprint"]["template"], "{{ true }}")

    def test_address_with_template_only_fingerprint(self):
        data, errors = validate_device(
            {"address": "AA:BB:CC:00:00:01", FP + "template": "{{ true }}"}
        )
        self.assertEqual(errors, {})
        self.assertEqual(data["fingerprint"]["pattern"], "")
        self.assertEqual(data["fingerprint"]["template"], "{{ true }}")

    def test_error_keys_declared(self):
        for key in (
            "invalid_source", "invalid_pattern", "invalid_mask", "invalid_offset", "invalid_mode",
            "invalid_address", "invalid_dedupe_window", "address_or_fingerprint_required",
        ):
            self.assertIn(key, ERROR_KEYS)


class UniqueIdTests(unittest.TestCase):
    def test_address(self):
        self.assertEqual(device_unique_id({"address": "AA:BB:CC:00:00:01"}), "AA:BB:CC:00:00:01")

    def test_fingerprint(self):
        data = {
            "address": None,
            "fingerprint": {"source": "raw", "pattern": "ffffee1b", "mode": "starts_with",
                            "offset": 0, "mask": None},
        }
        expected = "fp:" + hashlib.sha1(b"raw|ffffee1b|starts_with|0||").hexdigest()[:12]
        self.assertEqual(device_unique_id(data), expected)
        self.assertEqual(device_unique_id(data["fingerprint"] and {"fingerprint": data["fingerprint"]}), expected)

    def test_flow_error_keys_do_not_overlap(self):
        self.assertFalse(set(ERROR_KEYS) & set(FLOW_ERROR_KEYS))
        self.assertIn("invalid_template", FLOW_ERROR_KEYS)

    def test_template_only_fingerprints_differ(self):
        def fp(template):
            return {"address": None, "fingerprint": {
                "source": "raw", "pattern": "", "mode": "starts_with", "offset": 0,
                "mask": None, "template": template}}
        self.assertNotEqual(device_unique_id(fp("{{ true }}")), device_unique_id(fp("{{ false }}")))
        self.assertEqual(device_unique_id(fp("{{ true }}")), device_unique_id(fp("{{ true }}")))


if __name__ == "__main__":
    unittest.main()


class ValidateRuleNameTests(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(validate_rule_name("Button 1", set()), ("button_1", None))

    def test_collision(self):
        self.assertEqual(validate_rule_name("button-1", {"button_1"}), (None, "name_exists"))

    def test_required(self):
        self.assertEqual(validate_rule_name("  ", set()), (None, "name_required"))
        self.assertEqual(validate_rule_name(None, set()), (None, "name_required"))


class ValidateValueTests(unittest.TestCase):
    BYTES = {
        "value_mode": "bytes",
        "value_offset": 3,
        "value_length": 2,
        "value_byte_order": "little",
        "value_signed": True,
        "value_scale": 0.01,
        "value_precision": 2,
        "unit": "°C",
        "device_class": "temperature",
        "state_class": "measurement",
        "expire_after": 600,
    }

    def test_bytes(self):
        data, errors = validate_value(self.BYTES)
        self.assertEqual(errors, {})
        self.assertEqual(
            data,
            {
                "value": {
                    "mode": "bytes", "source": "raw", "offset": 3, "length": 2,
                    "byte_order": "little", "signed": True, "scale": 0.01, "add": 0.0,
                    "precision": 2,
                },
                "unit": "°C",
                "device_class": "temperature",
                "state_class": "measurement",
                "expire_after": 600,
            },
        )

    def test_defaults_and_none_classes(self):
        data, errors = validate_value({"device_class": "none", "state_class": "none"})
        self.assertEqual(errors, {})
        self.assertEqual(data["value"]["mode"], "bytes")
        self.assertEqual(data["value"]["length"], 1)
        self.assertEqual(data["value"]["scale"], 1.0)
        self.assertIsNone(data["value"]["precision"])
        self.assertIsNone(data["device_class"])
        self.assertIsNone(data["state_class"])
        self.assertIsNone(data["unit"])
        self.assertEqual(data["expire_after"], 0)

    def test_bad_value_spec(self):
        for field, bad in (
            ("value_length", 0), ("value_length", 9), ("value_length", 1.5),
            ("value_offset", -1), ("value_byte_order", "middle"), ("value_precision", 7),
            ("value_scale", "x"), ("value_add", "x"), ("value_scale", float("nan")),
        ):
            with self.subTest(field=field, bad=bad):
                data, errors = validate_value({**self.BYTES, field: bad})
                self.assertIsNone(data)
                self.assertEqual(errors, {field: "invalid_value_spec"})

    def test_bad_source(self):
        data, errors = validate_value({**self.BYTES, "value_source": "manufacturer:x"})
        self.assertIsNone(data)
        self.assertEqual(errors, {"value_source": "invalid_source"})

    def test_template_mode(self):
        data, errors = validate_value({"value_mode": "template"})
        self.assertIsNone(data)
        self.assertEqual(errors, {"value_template": "value_template_required"})
        data, errors = validate_value({"value_mode": "template", "value_template": " {{ raw[3] }} "})
        self.assertEqual(errors, {})
        self.assertEqual(data["value"], {"mode": "template", "template": "{{ raw[3] }}"})

    def test_unknown_mode(self):
        data, errors = validate_value({"value_mode": "magic"})
        self.assertIsNone(data)
        self.assertEqual(errors, {"value_mode": "invalid_value_spec"})

    def test_expire_after(self):
        for bad in (-1, 1.5, "x"):
            with self.subTest(bad=bad):
                data, errors = validate_value({**self.BYTES, "expire_after": bad})
                self.assertIsNone(data)
                self.assertEqual(errors, {"expire_after": "invalid_expire_after"})
        data, errors = validate_value({**self.BYTES, "expire_after": 0.0})
        self.assertEqual(data["expire_after"], 0)

    def test_new_error_keys_declared(self):
        for key in ("invalid_value_spec", "value_template_required", "invalid_expire_after",
                    "name_exists", "name_required"):
            self.assertIn(key, ERROR_KEYS)

