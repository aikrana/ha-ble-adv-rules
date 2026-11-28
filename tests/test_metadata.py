"""Metadata checks: manifest, translations, services and changelog stay consistent."""
import _engine_path  # noqa: F401

import json
import re
import unittest
from pathlib import Path

from engine.validate import ERROR_KEYS, FLOW_ERROR_KEYS

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "custom_components" / "ble_adv_rules"
STRINGS = PKG / "strings.json"
EN = PKG / "translations" / "en.json"
ES = PKG / "translations" / "es.json"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _paths(node, prefix=()):
    """All key paths of a nested dict, leaves included."""
    found = set()
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(prefix + (key,))
            found |= _paths(value, prefix + (key,))
    return found


def _strings(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    else:
        yield node


def _source(name: str) -> str:
    return (PKG / name).read_text(encoding="utf-8")


def _placeholder_names(text: str) -> list[str]:
    return sorted(re.findall(r"\{(\w+)\}", text))


def _flow_sections(strings):
    sub = strings["config_subentries"]
    return {
        "config": strings["config"],
        "options": strings["options"],
        "event_rule": sub["event_rule"],
        "sensor_rule": sub["sensor_rule"],
    }


class ManifestTests(unittest.TestCase):
    def test_key_order(self):
        manifest = _load(PKG / "manifest.json")
        rest = sorted(k for k in manifest if k not in ("domain", "name"))
        self.assertEqual(list(manifest), ["domain", "name"] + rest)

    def test_changelog_version_matches_manifest(self):
        version = _load(PKG / "manifest.json")["version"]
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        match = re.search(r"^## \[(\d+\.\d+\.\d+)\]", text, re.M)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), version)


class TranslationFileTests(unittest.TestCase):
    def test_strings_equal_english(self):
        self.assertEqual(_load(STRINGS), _load(EN))
        self.assertEqual(STRINGS.read_bytes(), EN.read_bytes())

    def test_spanish_has_same_keys(self):
        en, es = _paths(_load(EN)), _paths(_load(ES))
        self.assertEqual(sorted(en - es), [])
        self.assertEqual(sorted(es - en), [])

    def test_formatting(self):
        for path in (STRINGS, EN, ES):
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), path.name)
            self.assertNotIn(b"\r", raw, path.name)
            self.assertTrue(raw.endswith(b"}\n"), path.name)

    def test_no_urls_or_html(self):
        for path in (EN, ES):
            for text in _strings(_load(path)):
                self.assertIsNone(re.search(r"https?://|www\.", text), text)
                self.assertIsNone(re.search(r"<[a-zA-Z/]", text), text)

    def test_spanish_placeholders_match_english(self):
        def walk(en, es, trail=()):
            if isinstance(en, dict):
                for key in en:
                    walk(en[key], es[key], trail + (key,))
                return
            self.assertEqual(_placeholder_names(en), _placeholder_names(es), "/".join(trail))

        walk(_load(EN), _load(ES))


class FlowStringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = _load(STRINGS)
        cls.sections = _flow_sections(cls.strings)
        cls.config_src = _source("config_flow.py")
        cls.sub_src = _source("subentry_flows.py")

    def test_error_keys_in_every_error_section(self):
        for name, section in self.sections.items():
            for key in ERROR_KEYS + FLOW_ERROR_KEYS:
                self.assertIn(key, section.get("error", {}), f"{name}.error.{key}")

    def test_step_ids_exist(self):
        for source, names in (
            (self.config_src, ("config", "options")),
            (self.sub_src, ("event_rule", "sensor_rule")),
        ):
            step_ids = set(re.findall(r'step_id="(\w+)"', source))
            step_ids |= set(re.findall(r"async def async_step_(\w+)\(", source))
            self.assertTrue(step_ids)
            declared = set()
            for name in names:
                declared |= set(self.sections[name]["step"])
            self.assertLessEqual(step_ids, declared | {"manual", "save", "edit", "reconfigure"})

    def test_literals_in_code_are_declared(self):
        for source in (self.config_src, self.sub_src):
            for reason in re.findall(r'reason="(\w+)"', source):
                self.assertTrue(
                    any(reason in s.get("abort", {}) for s in self.sections.values()), reason
                )
            for key in re.findall(r'errors\[[^\]]+\]\s*=\s*"(\w+)"', source):
                self.assertIn(key, ERROR_KEYS + FLOW_ERROR_KEYS)
            for key in re.findall(r'\{"base":\s*"(\w+)"\}', source):
                self.assertIn(key, ERROR_KEYS + FLOW_ERROR_KEYS)
            for action in re.findall(r'progress_action="(\w+)"', source):
                self.assertIn(action, self.sections["config"]["progress"])
                self.assertIn(action, self.sections["event_rule"]["progress"])
                self.assertIn(action, self.sections["sensor_rule"]["progress"])

    def test_menu_options(self):
        for source, names in (
            (self.config_src, ("config",)),
            (self.sub_src, ("event_rule", "sensor_rule")),
        ):
            for step_id, options in re.findall(
                r'step_id="(\w+)",\s*menu_options=\[([^\]]*)\]', source
            ):
                for name in names:
                    menu = self.sections[name]["step"][step_id]["menu_options"]
                    self.assertEqual(set(menu), set(re.findall(r'"(\w+)"', options)), name)
        # The preview menu is built with the options on a separate line.
        for name in ("event_rule", "sensor_rule"):
            preview = self.sections[name]["step"]["preview"]["menu_options"]
            self.assertEqual(set(preview), {"save", "edit"})

    def test_description_placeholders(self):
        expected = {
            ("config", "device"): {"samples", "suggested"},
            ("event_rule", "rule"): {"samples", "suggested", "event_type"},
            ("sensor_rule", "rule"): {"samples", "suggested"},
            ("sensor_rule", "value"): {"samples", "suggested"},
            ("event_rule", "preview"): {"results"},
            ("sensor_rule", "preview"): {"results"},
        }
        for (section, step), names in expected.items():
            text = self.sections[section]["step"][step].get("description", "")
            self.assertEqual(set(_placeholder_names(text)), names, f"{section}.{step}")
        for section_name, section in self.sections.items():
            for step_id, step in section["step"].items():
                if (section_name, step_id) in expected:
                    continue
                for field in ("description", "title"):
                    self.assertEqual(
                        _placeholder_names(step.get(field, "")), [], f"{section_name}.{step_id}"
                    )

    def test_selector_translations(self):
        selector = self.strings["selector"]
        source = self.config_src + _source("flow_helpers.py") + self.sub_src
        keys = set(re.findall(r'translation_key="(\w+)"', source))
        self.assertEqual(
            keys,
            {
                "match_mode",
                "event_device_class",
                "value_mode",
                "byte_order",
                "sensor_device_class",
                "state_class",
            },
        )
        for key in keys:
            self.assertTrue(selector[key]["options"], key)
        expected = {
            "match_mode": {"starts_with", "contains", "equals"},
            "state_class": {"measurement", "total", "total_increasing", "none"},
            "byte_order": {"little", "big"},
            "value_mode": {"bytes", "template"},
            "event_device_class": {"button", "none", "motion"},
        }
        for key, options in expected.items():
            self.assertEqual(set(selector[key]["options"]), options, key)
        device_classes = selector["sensor_device_class"]["options"]
        self.assertIn("none", device_classes)
        self.assertIn("temperature", device_classes)
        for excluded in ("date", "timestamp", "enum"):
            self.assertNotIn(excluded, device_classes)

    def test_data_descriptions_have_labels(self):
        for name, section in self.sections.items():
            for step_id, step in section["step"].items():
                self.assertLessEqual(
                    set(step.get("data_description", {})), set(step.get("data", {})),
                    f"{name}.{step_id}",
                )

    def test_subentry_titles(self):
        sub = self.strings["config_subentries"]
        self.assertEqual(sub["event_rule"]["initiate_flow"]["user"], "Add event rule")
        self.assertEqual(sub["sensor_rule"]["initiate_flow"]["user"], "Add sensor rule")
        for rule in sub.values():
            self.assertIn("entry_type", rule)
            self.assertIn("reconfigure", rule["initiate_flow"])

    def test_entity_name(self):
        name = self.strings["entity"]["sensor"]["last_advertisement"]["name"]
        self.assertEqual(name, "Last advertisement")


class ServiceStringTests(unittest.TestCase):
    def test_capture_fields_documented(self):
        yaml_text = _source("services.yaml")
        self.assertRegex(yaml_text, r"(?m)^capture:")
        fields_block = yaml_text.split("fields:", 1)[1]
        fields = re.findall(r"^    (\w+):\s*$", fields_block, re.M)
        self.assertTrue(fields)
        for path in (STRINGS, ES):
            service = _load(path)["services"]["capture"]
            self.assertTrue(service["name"])
            self.assertTrue(service["description"])
            self.assertEqual(set(service["fields"]), set(fields))
            for field in fields:
                self.assertTrue(service["fields"][field]["name"], field)
                self.assertTrue(service["fields"][field]["description"], field)


if __name__ == "__main__":
    unittest.main()
