import _engine_path  # noqa: F401

import json
import unittest

from engine.ad import advert_from_raw
from engine.capture import CaptureCollector, format_table
from fixtures import BUTTON_CODES, rc14_style_packet

A1 = "AA:BB:CC:00:00:01"
A2 = "AA:BB:CC:00:00:02"
A3 = "AA:BB:CC:00:00:03"


def adv(address, raw, rssi=-60, time=100.0, source="scanner1"):
    return advert_from_raw(address=address, rssi=rssi, source=source, time=time, raw=raw)


def feed(collector):
    for i in range(3):
        collector.add(adv(A1, rc14_style_packet(i, 0x11, BUTTON_CODES[1]), rssi=-50, time=101.0 + i))
    same = rc14_style_packet(7, 0x22, BUTTON_CODES[2])
    for i in range(5):
        collector.add(adv(A2, same, rssi=-70, time=101.0 + i, source="scanner2"))
    for i in range(2):
        collector.add(adv(A3, rc14_style_packet(i, 0x33, BUTTON_CODES[3]), rssi=-95, time=101.0 + i))


def addresses(items):
    return [d["address"] for d in items]


class CaptureCollectorTest(unittest.TestCase):
    def test_counts_and_order(self):
        c = CaptureCollector(100.0)
        feed(c)
        cands = c.candidates()
        self.assertEqual(addresses(cands), [A1, A3, A2])
        self.assertEqual([d["adverts"] for d in cands], [3, 2, 5])
        self.assertEqual([d["distinct"] for d in cands], [3, 2, 1])
        self.assertEqual(cands[0]["rssi_max"], -50)
        self.assertEqual(set(cands[0]), {"address", "name", "adverts", "distinct", "rssi_max"})
        self.assertEqual(len(c.candidates(limit=2)), 2)

    def test_min_rssi(self):
        c = CaptureCollector(100.0, min_rssi=-90)
        feed(c)
        self.assertEqual(addresses(c.candidates()), [A1, A2])

    def test_address_filter(self):
        c = CaptureCollector(100.0, address="aa:bb:cc:00:00:02")
        feed(c)
        self.assertEqual(addresses(c.candidates()), [A2])

    def test_changed_only(self):
        c = CaptureCollector(100.0)
        feed(c)
        rep = c.report(changed_only=True, now=110.0)
        self.assertEqual(addresses(rep["devices"]), [A1, A3])

    def test_max_payloads(self):
        c = CaptureCollector(100.0, max_payloads=2)
        feed(c)
        self.assertEqual(len(c.distinct_adverts(A1)), 2)
        rep = c.report(now=110.0)
        first = rep["devices"][0]
        self.assertEqual(len(first["payloads"]), 2)
        self.assertEqual(first["distinct"], 3)

    def test_distinct_adverts_order(self):
        c = CaptureCollector(100.0)
        feed(c)
        self.assertEqual([a.raw[15] for a in c.distinct_adverts(A1)], [0, 1, 2])
        self.assertEqual(c.distinct_adverts("AA:BB:CC:FF:FF:FF"), [])

    def test_report_json_safe(self):
        c = CaptureCollector(100.0)
        feed(c)
        rep = c.report(now=110.5)
        json.dumps(rep)
        self.assertEqual(rep["duration"], 10.5)
        dev = rep["devices"][0]
        self.assertTrue(dev["suggested_pattern"].startswith("0201021b 05ffffee 1b112233 445566"))
        self.assertEqual(dev["sources"], ["scanner1"])
        p = dev["payloads"][1]
        self.assertEqual(p["t"], 2.0)
        self.assertEqual(p["rssi"], -50)
        self.assertEqual(p["source"], "scanner1")
        self.assertEqual(p["raw"], rc14_style_packet(1, 0x11, BUTTON_CODES[1]).hex())
        self.assertEqual(rep["devices"][2]["sources"], ["scanner2"])

    def test_max_devices(self):
        c = CaptureCollector(100.0)
        feed(c)
        self.assertEqual(len(c.report(max_devices=1, now=101.0)["devices"]), 1)

    def test_no_raw(self):
        from engine.model import Advert

        c = CaptureCollector(0.0)
        c.add(Advert("ZZ", None, None, 1.0, None, None, {0x004C: b"\x01\x02"}, {"0000fe95-0000-1000-8000-00805f9b34fb": b"\x03"}, ()))
        rep = c.report(now=2.0)
        dev = rep["devices"][0]
        self.assertEqual(dev["suggested_pattern"], "")
        self.assertEqual(dev["payloads"][0]["manufacturer"], {"0x004c": "0102"})
        self.assertEqual(dev["payloads"][0]["service_data"], {"0000fe95-0000-1000-8000-00805f9b34fb": "03"})
        self.assertIsNone(dev["payloads"][0]["raw"])
        json.dumps(rep)


class FormatTableTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(format_table([]), "")

    def test_rows_and_ruler(self):
        s1 = rc14_style_packet(1, 0x11, BUTTON_CODES[1])
        s2 = rc14_style_packet(2, 0x11, BUTTON_CODES[1])
        lines = format_table([s1, s2]).split("\n")
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].startswith(" 1  0201021b"))
        self.assertTrue(lines[2].startswith(" 2  0201021b"))
        ruler = lines[0]
        self.assertEqual(ruler.index("0"), lines[1].index("0201021b"))
        self.assertEqual(ruler.index("4"), lines[1].index("05ffffee"))
        self.assertEqual(ruler.index("8"), lines[1].index("1b112233"))

    def test_max_rows(self):
        self.assertEqual(len(format_table([b"\x01"] * 5, max_rows=2).split("\n")), 3)

    def test_merge_adds_unseen_device_once(self):
        c = CaptureCollector(100.0)
        c.merge(adv(A1, rc14_style_packet(1, 0x11, BUTTON_CODES[1]), time=105.0))
        cand = c.candidates()[0]
        self.assertEqual((cand["address"], cand["adverts"], cand["distinct"]), (A1, 1, 1))

    def test_merge_does_not_inflate_known_signature(self):
        c = CaptureCollector(100.0)
        first = rc14_style_packet(1, 0x11, BUTTON_CODES[1])
        c.add(adv(A1, first, time=101.0))
        c.merge(adv(A1, first, time=105.0))
        cand = c.candidates()[0]
        self.assertEqual((cand["adverts"], cand["distinct"]), (1, 1))

    def test_merge_counts_new_signature_of_known_device(self):
        c = CaptureCollector(100.0)
        c.add(adv(A1, rc14_style_packet(1, 0x11, BUTTON_CODES[1]), time=101.0))
        c.merge(adv(A1, rc14_style_packet(2, 0x11, BUTTON_CODES[1]), time=106.0))
        cand = c.candidates()[0]
        self.assertEqual((cand["adverts"], cand["distinct"]), (2, 2))

    def test_merge_respects_address_and_rssi_filters(self):
        c = CaptureCollector(100.0, address=A1, min_rssi=-80)
        c.merge(adv(A2, b"", time=105.0))
        c.merge(adv(A1, b"", rssi=-90, time=105.0))
        self.assertEqual(c.candidates(), [])


if __name__ == "__main__":
    unittest.main()
