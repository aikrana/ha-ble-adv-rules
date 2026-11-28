"""The worked examples in README.md must stay true: every number below is quoted there."""
import _engine_path  # noqa: F401

import unittest
from pathlib import Path

from engine.ad import advert_from_raw
from engine.capture import CaptureCollector, format_table
from engine.extract import ByteValueSpec, extract_value
from engine.pattern import parse_pattern, pattern_matches, suggest_pattern
from engine.sources import parse_source, resolve
from fixtures import BUTTON_CODES, rc14_style_packet

README = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
ADDRESS = "AA:BB:CC:00:00:01"

EX1_TABLE = """    0        4        8        12       16       20       24       28
 1  0201021b 05ffffee 1b112233 4455662a a1b2c3d4 5c10674b 76cc013d 541234
 2  0201021b 05ffffee 1b112233 4455662b a1b2c3d4 115d2b06 3b814c70 191234
 3  0201021b 05ffffee 1b112233 4455662c a1b2c3d4 7e324769 54ee231f 761234
 4  0201021b 05ffffee 1b112233 4455662d a1b2c3d4 a3ef9bb4 8933fec2 ab1234"""
EX1_SUGGESTED = "0201021b 05ffffee 1b112233 445566?? a1b2c3d4 ???????? ???????? ??1234"
EX1_KEYS = [(0x2A, 0x5C, 1), (0x2B, 0x11, 2), (0x2C, 0x7E, 3), (0x2D, 0xA3, 4)]
EX1_XOR = {1: 59, 2: 58, 3: 57, 4: 56}


def advert(raw: bytes):
    return advert_from_raw(address=ADDRESS, rssi=-60, source="x", time=0.0, raw=raw)


def ex1_packets():
    return [rc14_style_packet(c, k, BUTTON_CODES[n]) for c, k, n in EX1_KEYS]


class ReadmeExamplesTest(unittest.TestCase):
    def test_example_1_table_and_suggestion(self):
        packets = ex1_packets()
        self.assertEqual(format_table(packets), EX1_TABLE)
        self.assertIn(EX1_TABLE, README)
        self.assertEqual(suggest_pattern(packets), EX1_SUGGESTED)
        self.assertIn(EX1_SUGGESTED, README)
        # The template line and the other keys' numbers quoted in the example.
        self.assertIn("bitwise_xor(raw[22]) == 59", README)
        for number in ("`58` (`0x3a`)", "`57` (`0x39`)", "`56` (`0x38`)"):
            self.assertIn(number, README)
        self.assertIn("`0201021b05ffffee1b`", README)
        self.assertIn("Byte 15 is a counter: `2a`, `2b`, `2c`, `2d`.", README)
        for packet, pair in zip(
            ex1_packets(),
            ("`5c ^ 67 = 3b` for key 1", "`11 ^ 2b = 3a` for key 2", "`7e ^ 47 = 39` for key 3", "`a3 ^ 9b = 38` for key 4"),
        ):
            self.assertIn(pair, README)
            left, right = pair.split("`")[1].split(" = ")[0].split(" ^ ")
            self.assertEqual((packet[20], packet[22]), (int(left, 16), int(right, 16)))
        self.assertEqual([p[15] for p in ex1_packets()], [0x2A, 0x2B, 0x2C, 0x2D])

    def test_example_1_template_arithmetic_and_header(self):
        header = parse_pattern("0201021b05ffffee1b")
        for packet, (_counter, _key, number) in zip(ex1_packets(), EX1_KEYS):
            with self.subTest(key=number):
                self.assertEqual(len(packet), 31)
                self.assertTrue(pattern_matches(header, packet, "starts_with", 0))
                self.assertEqual(packet[20] ^ packet[22], EX1_XOR[number])
        self.assertEqual(
            [EX1_XOR[n] for n in (1, 2, 3, 4)],
            [0x3B, 0x3A, 0x39, 0x38],
        )

    def test_example_1_ruler_claims(self):
        packet = ex1_packets()[0]
        pattern = parse_pattern("a1b2c3d4")
        self.assertTrue(pattern_matches(pattern, packet, "starts_with", 16))
        self.assertTrue(pattern_matches(pattern, packet, "contains", 0))
        self.assertFalse(pattern_matches(pattern, packet, "contains", 17))
        self.assertFalse(pattern_matches(pattern, packet, "starts_with", 0))

    def test_example_2_masked_manufacturer_byte(self):
        packet = bytes.fromhex("02010607ff341201a27f00")
        data = resolve(parse_source("manufacturer:0x1234"), advert(packet))
        self.assertEqual(data.hex(), "01a27f00")
        self.assertIn("`02010607ff341201a27f00`", README)
        self.assertIn("`01 a2 7f 00`", README)
        self.assertIn("`ff 34 12 01 a2 7f 00`", README)
        self.assertIn("`01?2`", README)
        self.assertIn("| `0102` | `ff0f` |", README)
        self.assertIn("| Pattern | `0102` |", README)
        self.assertIn("| Mask | `ff0f` |", README)
        self.assertIn("`01 a1 7f 00` (key 1) or `01 a3 7f 00` (key 3)", README)
        # Pattern 80 / mask 80 at offset 1: top bit of byte 1 set (a2 does, 22 does not).
        top_bit = parse_pattern("80", "80")
        self.assertTrue(pattern_matches(top_bit, bytes.fromhex("01a27f00"), "starts_with", 1))
        self.assertFalse(pattern_matches(top_bit, bytes.fromhex("01227f00"), "starts_with", 1))
        self.assertIn("| `80` | `80` | with **Offset** `1`: byte 1 has its top bit set (`a2` does, `22` does not).", README)
        masked = parse_pattern("0102", "ff0f")
        wild = parse_pattern("01?2")
        for hex_data, expected in (("01a27f00", True), ("0102", True), ("01a17f00", False), ("01a37f00", False)):
            with self.subTest(data=hex_data):
                self.assertIs(pattern_matches(masked, bytes.fromhex(hex_data)), expected)
                self.assertIs(pattern_matches(wild, bytes.fromhex(hex_data)), expected)

    def test_example_3_thermometer(self):
        data = resolve(
            parse_source("service_data:181a"), advert(bytes.fromhex("02010606161a18a8085c"))
        )
        self.assertEqual(data.hex(), "a8085c")
        self.assertIn("`02010606161a18a8085c`", README)
        self.assertIn("`a8 08 5c`", README)
        self.assertIn("`da fd 57`", README)
        temperature = ByteValueSpec(0, 2, "little", True, 0.01, 0, 2)
        battery = ByteValueSpec(2, 1, "little", False)
        self.assertEqual(extract_value(temperature, data), 22.16)
        self.assertEqual(extract_value(battery, data), 92)
        cold = bytes.fromhex("dafd57")
        self.assertEqual(extract_value(temperature, cold), -5.5)
        self.assertEqual(extract_value(battery, cold), 87)
        for quoted in (
            "**22.16 °C**",
            "**92 %**",
            "**\u22125.5 °C**",
            "battery 87 %",
            "`0x08a8` = 2216",
            "`0xfdda` = \u2212550",
        ):
            self.assertIn(quoted, README)

    def test_example_4_ibeacon(self):
        packet = bytes.fromhex("0201061aff4c00021500112233445566778899aabbccddeeff0001002ac5")
        data = resolve(parse_source("manufacturer:0x004c"), advert(packet))
        self.assertEqual(
            format_table([data]),
            "    0        4        8        12       16       20\n"
            " 1  02150011 22334455 66778899 aabbccdd eeff0001 002ac5",
        )
        self.assertEqual(extract_value(ByteValueSpec(18, 2, "big", False), data), 1)
        self.assertEqual(extract_value(ByteValueSpec(20, 2, "big", False), data), 42)
        self.assertIn("`0201061aff4c00021500112233445566778899aabbccddeeff0001002ac5`", README)
        self.assertIn(" 1  02150011 22334455 66778899 aabbccdd eeff0001 002ac5", README)
        self.assertIn("major `1`, minor `42`", README)
        self.assertIn("first byte of `0001` (major = 1)", README)
        self.assertIn("the first of `002a` (minor = 42)", README)
        self.assertIn("`0215 00112233445566778899aabbccddeeff`", README)
        self.assertIn("| Value offset / length | `18` / `2` | `20` / `2` |", README)
        self.assertIn("`manufacturer:0x004c`", README)
        self.assertTrue(pattern_matches(parse_pattern("0215"), data))
        self.assertTrue(
            pattern_matches(parse_pattern("0215 00112233445566778899aabbccddeeff"), data)
        )

    def test_example_5_any_packet(self):
        pattern = parse_pattern("??")
        self.assertFalse(pattern_matches(pattern, b""))
        self.assertTrue(pattern_matches(pattern, b"\x01"))
        self.assertIn("`??` matches any packet with at least one byte", README)

    def test_capture_response_example(self):
        packets = ex1_packets()
        collector = CaptureCollector(0.0)
        for i, packet in enumerate(packets):
            collector.add(
                advert_from_raw(
                    address=ADDRESS,
                    rssi=-62 + i,
                    source="AA:AA:AA:00:00:01",
                    time=float(i),
                    raw=packet,
                )
            )
        collector.add(
            advert_from_raw(
                address=ADDRESS,
                rssi=-59,
                source="AA:AA:AA:00:00:01",
                time=5.0,
                raw=packets[0],
            )
        )
        device = collector.report(now=10.0)["devices"][0]
        self.assertEqual((device["adverts"], device["distinct"]), (5, 4))
        self.assertEqual(device["suggested_pattern"], EX1_SUGGESTED)
        self.assertEqual(device["payloads"][0]["raw"], packets[0].hex())
        self.assertEqual(device["payloads"][1]["raw"], packets[1].hex())
        self.assertIn(f'"raw": "{packets[0].hex()}"', README)
        self.assertIn(f'"raw": "{packets[1].hex()}"', README)
        self.assertIn('"adverts": 5,', README)
        self.assertIn('"distinct": 4,', README)
        self.assertIn('"rssi_max": -59,', README)
        self.assertIn(f'"suggested_pattern": "{EX1_SUGGESTED}"', README)


if __name__ == "__main__":
    unittest.main()
