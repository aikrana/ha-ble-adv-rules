import _engine_path  # noqa: F401

import unittest

from engine.extract import ByteValueSpec, ExtractError, extract_value, validate_spec

DATA = bytes.fromhex("2c09e8fe64")


class ExtractTest(unittest.TestCase):
    def test_plain_int(self):
        value = extract_value(ByteValueSpec(0, 2, "little", False), DATA)
        self.assertEqual(value, 2348)
        self.assertIsInstance(value, int)

    def test_scaled(self):
        spec = ByteValueSpec(0, 2, "little", False, scale=0.01, precision=2)
        self.assertEqual(extract_value(spec, DATA), 23.48)

    def test_signed(self):
        spec = ByteValueSpec(2, 2, "little", True, scale=0.01, precision=2)
        self.assertEqual(extract_value(spec, DATA), -2.8)

    def test_big_endian(self):
        self.assertEqual(extract_value(ByteValueSpec(0, 2, "big", False), DATA), 11273)

    def test_last_byte_and_too_short(self):
        self.assertEqual(extract_value(ByteValueSpec(4, 1, "little", False), DATA), 100)
        self.assertIsNone(extract_value(ByteValueSpec(4, 2, "little", False), DATA))

    def test_add_gives_float(self):
        value = extract_value(ByteValueSpec(4, 1, "little", False, add=0.5), DATA)
        self.assertEqual(value, 100.5)

    def test_validate(self):
        validate_spec(ByteValueSpec(0, 8, "big", True, precision=6))
        for spec in (
            ByteValueSpec(0, 9, "little", False),
            ByteValueSpec(0, 0, "little", False),
            ByteValueSpec(-1, 1, "little", False),
            ByteValueSpec(0, 1, "middle", False),
            ByteValueSpec(0, 1, "little", False, precision=7),
            ByteValueSpec(0, 1, "little", False, precision=-1),
        ):
            with self.subTest(spec=spec):
                with self.assertRaises(ExtractError):
                    validate_spec(spec)


if __name__ == "__main__":
    unittest.main()
