import _engine_path  # noqa: F401

import unittest

from engine.dedupe import SignatureMap


class SignatureMapTest(unittest.TestCase):
    def test_record_and_lookup(self):
        m = SignatureMap(size=4)
        m.record(b"a", ["s1", "s2"])
        self.assertEqual(m.lookup(b"a"), frozenset({"s1", "s2"}))
        self.assertEqual(m.lookup(b"missing"), frozenset())

    def test_contains_does_not_depend_on_ids(self):
        m = SignatureMap(size=4)
        m.record(b"a", [])
        self.assertIn(b"a", m)
        self.assertNotIn(b"b", m)

    def test_record_replaces(self):
        m = SignatureMap(size=4)
        m.record(b"a", ["s1"])
        m.record(b"a", [])
        self.assertEqual(m.lookup(b"a"), frozenset())

    def test_lru_eviction(self):
        m = SignatureMap(size=2)
        m.record("a", ["1"])
        m.record("b", ["2"])
        m.lookup("a")  # a is now most recent
        m.record("c", ["3"])
        self.assertEqual(m.lookup("b"), frozenset())
        self.assertEqual(m.lookup("a"), frozenset({"1"}))
        self.assertEqual(m.lookup("c"), frozenset({"3"}))

    def test_minimum_size(self):
        m = SignatureMap(size=0)
        m.record("a", ["1"])
        self.assertEqual(m.lookup("a"), frozenset({"1"}))
