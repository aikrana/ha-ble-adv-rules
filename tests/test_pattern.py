import _engine_path  # noqa: F401

import unittest

from engine.pattern import (
    MATCH_MODES,
    PatternError,
    format_hex,
    normalize_pattern_text,
    parse_pattern,
    pattern_matches,
    suggest_pattern,
)

H = bytes.fromhex


class ParseTests(unittest.TestCase):
    def test_wildcard_byte(self):
        p = parse_pattern("02 01 ?? 1b")
        self.assertEqual(p.values, H("0201001b"))
        self.assertEqual(p.masks, H("ffff00ff"))

    def test_wildcard_nibble(self):
        self.assertEqual(parse_pattern("0?").masks, b"\xf0")
        self.assertEqual(parse_pattern("3?", mask="ff").masks, b"\xf0")

    def test_separators_and_case(self):
        self.assertEqual(parse_pattern("AA:bb-CC_dd").values, H("aabbccdd"))

    def test_errors(self):
        for bad in ("0", "zz"):
            with self.assertRaises(PatternError):
                parse_pattern(bad)
        with self.assertRaises(PatternError):
            parse_pattern("3a", mask="ffff")

    def test_modes(self):
        self.assertEqual(MATCH_MODES, ("starts_with", "contains", "equals"))


class MatchTests(unittest.TestCase):
    def test_masked(self):
        p = parse_pattern("30", mask="f0")
        self.assertTrue(pattern_matches(p, b"\x3a"))
        self.assertFalse(pattern_matches(p, b"\x4a"))

    def test_empty_pattern(self):
        p = parse_pattern("")
        self.assertTrue(pattern_matches(p, b""))
        self.assertTrue(pattern_matches(p, b"\x01"))

    def test_modes_and_offsets(self):
        data = H("00112233")
        p = parse_pattern("2233")
        self.assertTrue(pattern_matches(p, data, "starts_with", 2))
        self.assertFalse(pattern_matches(p, data, "starts_with", 1))
        self.assertTrue(pattern_matches(p, data, "contains"))
        self.assertFalse(pattern_matches(p, data, "contains", 3))
        self.assertTrue(pattern_matches(parse_pattern("00112233"), data, "equals"))
        self.assertFalse(pattern_matches(parse_pattern("00112233"), H("0011223344"), "equals"))
        self.assertTrue(pattern_matches(parse_pattern("112233"), data, "equals", 1))
        self.assertFalse(pattern_matches(parse_pattern("0011223344"), data, "starts_with"))

    def test_unknown_mode(self):
        with self.assertRaises(PatternError):
            pattern_matches(parse_pattern("00"), b"\x00", "nope")


class HelperTests(unittest.TestCase):
    def test_suggest(self):
        self.assertEqual(suggest_pattern([H("01020304"), H("01050304")]), "01??0304")
        self.assertEqual(suggest_pattern([H("0102"), H("0103")]), "01")
        self.assertEqual(suggest_pattern([H("0102030405"), H("01020304")]), "01020304")
        self.assertEqual(suggest_pattern([]), "")

    def test_normalize(self):
        self.assertEqual(normalize_pattern_text("0201021B05FF ?? ee"), "0201021b 05ff??ee")
        self.assertEqual(normalize_pattern_text(""), "")

    def test_format_hex(self):
        self.assertEqual(format_hex(H("0201021b05")), "0201021b 05")


if __name__ == "__main__":
    unittest.main()
