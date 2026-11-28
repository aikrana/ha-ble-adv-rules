"""Generate the integration brand icons (pure stdlib, deterministic).

Usage: python scripts/make_brand_icons.py

Writes custom_components/ble_adv_rules/brand/icon.png and dark_icon.png
(256x256 RGBA).  The glyph is an original design: a dot with two arcs
radiating up-right (a broadcast mark) framed by a pair of square brackets
(a rule/filter hint) on a rounded square.
"""
import math
import struct
import zlib
from pathlib import Path

SIZE = 256
SS = 4  # supersampling factor
OUT = Path(__file__).resolve().parent.parent / "custom_components" / "ble_adv_rules" / "brand"

LIGHT = {"bg": (0x1E, 0x88, 0xE5), "fg": (0xFF, 0xFF, 0xFF)}
DARK = {"bg": (0x90, 0xCA, 0xF9), "fg": (0x0B, 0x25, 0x45)}

CORNER = 56.0
DOT = (98.0, 164.0)
DOT_R = 17.0
ARC_RADII = (46.0, 74.0)
ARC_W = 14.0
ARC_A0, ARC_A1 = math.radians(8), math.radians(82)  # counter-clockwise from +x, y up
BRACKET_W = 12.0


def _rect(x, y, x0, y0, x1, y1):
    return x0 <= x <= x1 and y0 <= y <= y1


def in_background(x, y):
    cx = min(max(x, CORNER), SIZE - CORNER)
    cy = min(max(y, CORNER), SIZE - CORNER)
    return (x - cx) ** 2 + (y - cy) ** 2 <= CORNER ** 2


def _arc_end(r, a):
    return DOT[0] + r * math.cos(a), DOT[1] - r * math.sin(a)


def in_glyph(x, y):
    dx, dy = x - DOT[0], y - DOT[1]
    if dx * dx + dy * dy <= DOT_R ** 2:
        return True
    d = math.hypot(dx, dy)
    ang = math.atan2(-dy, dx)
    half = ARC_W / 2
    for r in ARC_RADII:
        if abs(d - r) <= half and ARC_A0 <= ang <= ARC_A1:
            return True
        for a in (ARC_A0, ARC_A1):  # round caps
            ex, ey = _arc_end(r, a)
            if (x - ex) ** 2 + (y - ey) ** 2 <= half ** 2:
                return True
    # Square brackets: [ and ]
    t, b, w = 62.0, 194.0, BRACKET_W
    if _rect(x, y, 38, t, 38 + w, b) or _rect(x, y, 38, t, 64, t + w) or _rect(x, y, 38, b - w, 64, b):
        return True
    rx = SIZE - 38
    if _rect(x, y, rx - w, t, rx, b) or _rect(x, y, rx - 26, t, rx, t + w) or _rect(x, y, rx - 26, b - w, rx, b):
        return True
    return False


def render(colors):
    bg, fg = colors["bg"], colors["fg"]
    step = 1.0 / SS
    rows = []
    n = SS * SS
    for py in range(SIZE):
        row = bytearray([0])  # filter type 0
        for px in range(SIZE):
            cov_bg = cov_fg = 0
            for sy in range(SS):
                y = py + (sy + 0.5) * step
                for sx in range(SS):
                    x = px + (sx + 0.5) * step
                    if in_background(x, y):
                        cov_bg += 1
                        if in_glyph(x, y):
                            cov_fg += 1
            if cov_bg == 0:
                row += b"\x00\x00\x00\x00"
                continue
            f = cov_fg / cov_bg
            rgb = [round(bg[i] * (1 - f) + fg[i] * f) for i in range(3)]
            row += bytes(rgb) + bytes([round(255 * cov_bg / n)])
        rows.append(bytes(row))
    return b"".join(rows)


def _chunk(ctype, body):
    return (struct.pack(">I", len(body)) + ctype + body
            + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF))


def png_bytes(raw):
    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b""))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, colors in (("icon.png", LIGHT), ("dark_icon.png", DARK)):
        (OUT / name).write_bytes(png_bytes(render(colors)))
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
