"""Synthetic advertisement packets shared by the tests."""

RC14_STYLE_HEADER = bytes.fromhex("0201021b05ffffee1b112233445566")

BUTTON_CODES = {1: 0x3B, 2: 0x3A, 3: 0x39, 4: 0x38}


def rc14_style_packet(counter: int, key: int, button_code: int) -> bytes:
    """Build a 31-byte packet: raw[15] is the counter, raw[20] ^ raw[22] is the button code."""
    body = bytes(b ^ key for b in [0x00, 0x4C, button_code, 0x17, 0x2A, 0x90, 0x5D, 0x61, 0x08])
    return RC14_STYLE_HEADER + bytes([counter]) + bytes.fromhex("a1b2c3d4") + body + bytes.fromhex("1234")
