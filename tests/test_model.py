import _engine_path  # noqa: F401

import unittest

from engine.model import Advert, fields_signature, signature


def make(raw=None, manufacturer=None, service_data=None, name=None):
    return Advert("AA:BB:CC:DD:EE:FF", -60, "scanner", 1.0, name, raw,
                  manufacturer or {}, service_data or {}, ())


class FieldsSignatureTest(unittest.TestCase):
    def test_ignores_raw(self):
        a = make(raw=b"\x01\x02", manufacturer={0x004C: b"\x01"}, name="x")
        b = make(raw=None, manufacturer={0x004C: b"\x01"}, name="x")
        self.assertEqual(fields_signature(a), fields_signature(b))

    def test_differs_on_fields(self):
        base = make(manufacturer={0x004C: b"\x01"}, name="x")
        self.assertNotEqual(fields_signature(base), fields_signature(make(manufacturer={0x004C: b"\x02"}, name="x")))
        self.assertNotEqual(fields_signature(base), fields_signature(make(manufacturer={0x004C: b"\x01"}, name="y")))
        self.assertNotEqual(
            fields_signature(base),
            fields_signature(make(manufacturer={0x004C: b"\x01"}, service_data={"fe95": b"\x00"}, name="x")),
        )

    def test_hashable_and_order_independent(self):
        a = make(manufacturer={1: b"a", 2: b"b"})
        b = make(manufacturer={2: b"b", 1: b"a"})
        self.assertEqual(hash(fields_signature(a)), hash(fields_signature(b)))

    def test_signature_without_raw_is_fields_signature(self):
        a = make(manufacturer={1: b"a"})
        self.assertEqual(signature(a), fields_signature(a))

    def test_signature_with_raw_is_raw(self):
        self.assertEqual(signature(make(raw=b"\x09")), b"\x09")


if __name__ == "__main__":
    unittest.main()
