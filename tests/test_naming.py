import _engine_path  # noqa: F401

import unittest

from engine.naming import coerce_bool, event_type_slug


class NamingTest(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(event_type_slug("Button 1"), "button_1")
        self.assertEqual(event_type_slug("  Tecla Ñ #2 "), "tecla_n_2")
        self.assertEqual(event_type_slug("!!!"), "event")
        self.assertEqual(event_type_slug(""), "event")

    def test_coerce_bool(self):
        for value in (True, 1, 2.5, "true", " On ", "YES", "1", "enable"):
            with self.subTest(value=value):
                self.assertIs(coerce_bool(value), True)
        for value in (False, 0, 0.0, "", "false", "off", "no", None, "abc"):
            with self.subTest(value=value):
                self.assertIs(coerce_bool(value), False)

    def test_coerce_bool_numeric_strings(self):
        for value in ("64", "2", "59", "1.0", " -3 ", "0.5", "1e3", 2**70, 1e300):
            with self.subTest(value=value):
                self.assertIs(coerce_bool(value), True)
        for value in ("0", "0.0", " 00 ", "-0", "nan", "inf", "-inf", "1e999", "0x10", "1,5"):
            with self.subTest(value=value):
                self.assertIs(coerce_bool(value), False)
        self.assertIs(coerce_bool(float("nan")), False)
        self.assertIs(coerce_bool(float("inf")), False)


if __name__ == "__main__":
    unittest.main()
