import _engine_path  # noqa: F401

import unittest

from engine.model import Advert
from engine.sources import Source, SourceError, parse_source, resolve, source_to_text

FULL = "0000fcd2-0000-1000-8000-00805f9b34fb"


def make_advert(**kw) -> Advert:
    base = dict(
        address="AA:BB:CC:00:00:01", rssi=-60, source="test", time=1.0, name=None,
        raw=None, manufacturer={}, service_data={}, service_uuids=(),
    )
    base.update(kw)
    return Advert(**base)


class ParseSourceTest(unittest.TestCase):
    def test_manufacturer_decimal_and_hex(self):
        self.assertEqual(parse_source(" Manufacturer:89 "), Source("manufacturer", 0x59))
        self.assertEqual(parse_source("manufacturer:0x0059"), Source("manufacturer", 0x59))

    def test_raw(self):
        self.assertEqual(parse_source(" RAW "), Source("raw", None))

    def test_service_data_short_uuid(self):
        self.assertEqual(parse_source("service_data:FCD2").key, FULL)

    def test_errors(self):
        for text in ("foo", "manufacturer:", "manufacturer:70000", "service_data:zz"):
            with self.subTest(text=text):
                with self.assertRaises(SourceError):
                    parse_source(text)

    def test_to_text(self):
        self.assertEqual(source_to_text(Source("manufacturer", 89)), "manufacturer:0x0059")
        self.assertEqual(source_to_text(Source("raw", None)), "raw")
        self.assertEqual(source_to_text(Source("service_data", FULL)), f"service_data:{FULL}")


class ResolveTest(unittest.TestCase):
    def test_raw(self):
        self.assertEqual(resolve(Source("raw", None), make_advert(raw=b"\x01")), b"\x01")
        self.assertIsNone(resolve(Source("raw", None), make_advert()))

    def test_manufacturer(self):
        advert = make_advert(manufacturer={0x59: b"\x01\x02"})
        self.assertEqual(resolve(Source("manufacturer", 0x59), advert), b"\x01\x02")
        self.assertIsNone(resolve(Source("manufacturer", 0x60), advert))

    def test_service_data_from_short_form(self):
        advert = make_advert(service_data={FULL: b"\x09"})
        self.assertEqual(resolve(parse_source("service_data:fcd2"), advert), b"\x09")
        self.assertIsNone(resolve(parse_source("service_data:fcd3"), advert))


if __name__ == "__main__":
    unittest.main()
