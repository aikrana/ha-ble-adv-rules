import _engine_path  # noqa: F401

import unittest

from engine.ad import (
    advert_from_fields,
    advert_from_raw,
    normalize_address,
    normalize_uuid,
    parse_ad,
)
from engine.model import Advert, signature
from fixtures import rc14_style_packet

ADDR = "AA:BB:CC:00:00:01"
BASE = "-0000-1000-8000-00805f9b34fb"


def from_raw(raw: bytes, **kw) -> Advert:
    return advert_from_raw(address=ADDR, rssi=-60, source="test", time=1.0, raw=raw, **kw)


class AdTests(unittest.TestCase):
    def test_rc14_style_structures(self):
        structs = parse_ad(rc14_style_packet(0x69, 0xF6, 0x3B))
        self.assertEqual([s.type for s in structs], [0x01, 0x05])
        self.assertEqual([len(s.data) for s in structs], [1, 26])

    def test_uuid32_list_ignores_leftover(self):
        advert = from_raw(rc14_style_packet(0x69, 0xF6, 0x3B))
        self.assertEqual(len(advert.service_uuids), 6)
        self.assertEqual(advert.service_uuids[0], "1beeffff" + BASE)

    def test_service_data_16(self):
        advert = from_raw(bytes.fromhex("020106" "0516d2fc4001"))
        self.assertEqual(advert.service_data, {"0000fcd2" + BASE: b"\x40\x01"})

    def test_manufacturer(self):
        advert = from_raw(bytes.fromhex("020106" "06ff5900aabbcc"))
        self.assertEqual(advert.manufacturer, {0x0059: bytes.fromhex("aabbcc")})

    def test_service_data_128_and_uuid128(self):
        uuid = "12345678-1234-5678-1234-56789abcdef0"
        le = bytes.fromhex(uuid.replace("-", ""))[::-1]
        sd = bytes([1 + 16 + 2, 0x21]) + le + b"\x01\x02"
        ul = bytes([1 + 16, 0x07]) + le
        advert = from_raw(sd + ul)
        self.assertEqual(advert.service_data, {uuid: b"\x01\x02"})
        self.assertEqual(advert.service_uuids, (uuid,))

    def test_name_from_packet(self):
        advert = from_raw(bytes.fromhex("0709" + b"Thermo".hex()))
        self.assertEqual(advert.name, "Thermo")

    def test_name_equal_to_address_is_dropped(self):
        advert = advert_from_fields(
            address=ADDR, rssi=None, source=None, time=0.0, name="aa-bb-cc-00-00-01",
            manufacturer={}, service_data={}, service_uuids=[],
        )
        self.assertIsNone(advert.name)

    def test_truncated_and_padding(self):
        self.assertEqual([s.type for s in parse_ad(bytes.fromhex("020106" "05ff5900"))], [0x01])
        self.assertEqual([s.type for s in parse_ad(bytes.fromhex("020106" "00" "0309aa"))], [0x01])
        self.assertEqual(parse_ad(b""), [])

    def test_fields_without_raw(self):
        advert = advert_from_fields(
            address=ADDR, rssi=-50, source="s", time=2.0, name=None,
            manufacturer={}, service_data={"FCD2": b"\x01"}, service_uuids=["181a"],
        )
        self.assertIsNone(advert.raw)
        self.assertEqual(advert.service_data, {"0000fcd2" + BASE: b"\x01"})
        self.assertEqual(advert.service_uuids, ("0000181a" + BASE,))

    def test_normalize_uuid(self):
        self.assertEqual(normalize_uuid("FCD2"), "0000fcd2" + BASE)
        self.assertEqual(normalize_uuid("0xfcd2"), "0000fcd2" + BASE)
        self.assertEqual(normalize_uuid("1beeffff"), "1beeffff" + BASE)
        self.assertEqual(
            normalize_uuid("12345678-1234-5678-1234-56789ABCDEF0"),
            "12345678-1234-5678-1234-56789abcdef0",
        )
        self.assertEqual(
            normalize_uuid("12345678123456781234" "56789ABCDEF0"),
            "12345678-1234-5678-1234-56789abcdef0",
        )
        for bad in ("zz", "123"):
            with self.assertRaises(ValueError):
                normalize_uuid(bad)

    def test_normalize_address(self):
        for text in ("aa-bb-cc-00-00-01", "aabbcc000001", "AA:bb:CC:00:00:01"):
            self.assertEqual(normalize_address(text), ADDR)
        for bad in ("AA:BB", "GG:BB:CC:00:00:01"):
            with self.assertRaises(ValueError):
                normalize_address(bad)

    def test_signature(self):
        raw = bytes.fromhex("020106" "06ff5900aabbcc")
        self.assertEqual(signature(from_raw(raw)), signature(from_raw(raw)))

        def fields(data: bytes) -> Advert:
            return advert_from_fields(
                address=ADDR, rssi=None, source=None, time=0.0, name="n",
                manufacturer={1: data}, service_data={}, service_uuids=[],
            )

        self.assertEqual(signature(fields(b"a")), signature(fields(b"a")))
        self.assertNotEqual(signature(fields(b"a")), signature(fields(b"b")))


if __name__ == "__main__":
    unittest.main()
