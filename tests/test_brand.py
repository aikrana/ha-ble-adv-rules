"""Validate the generated brand PNGs (stdlib only)."""
import struct
import unittest
import zlib
from pathlib import Path

BRAND = Path(__file__).resolve().parent.parent / "custom_components" / "ble_adv_rules" / "brand"
SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunks(data):
    pos = len(SIGNATURE)
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
        yield ctype, body, crc
        pos += 12 + length


class BrandIconTests(unittest.TestCase):
    def _check(self, name):
        data = (BRAND / name).read_bytes()
        self.assertEqual(data[:8], SIGNATURE)
        chunks = list(_chunks(data))
        self.assertEqual(chunks[0][0], b"IHDR")
        self.assertEqual(chunks[-1][0], b"IEND")
        for ctype, body, crc in chunks:
            self.assertEqual(zlib.crc32(ctype + body) & 0xFFFFFFFF, crc, ctype)
        width, height, depth, color = struct.unpack(">IIBB", chunks[0][1][:10])
        self.assertEqual((width, height, depth, color), (256, 256, 8, 6))
        raw = zlib.decompress(b"".join(b for t, b, _ in chunks if t == b"IDAT"))
        self.assertEqual(len(raw), 256 * (1 + 256 * 4))
        # Transparent corner, opaque centre-ish background.
        self.assertEqual(raw[1 + 3], 0)

    def test_icon(self):
        self._check("icon.png")

    def test_dark_icon(self):
        self._check("dark_icon.png")


if __name__ == "__main__":
    unittest.main()
