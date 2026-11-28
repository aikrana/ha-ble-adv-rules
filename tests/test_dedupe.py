import _engine_path  # noqa: F401

import unittest

from engine.dedupe import Deduper


class DeduperTest(unittest.TestCase):
    def test_sliding_window(self):
        d = Deduper(1.0)
        self.assertTrue(d.accept("a", 0))
        self.assertFalse(d.accept("a", 0.8))
        self.assertFalse(d.accept("a", 1.6))
        self.assertTrue(d.accept("a", 2.7))
        self.assertTrue(d.accept("b", 2.8))
        self.assertFalse(d.accept("a", 2.9))

    def test_lru_eviction(self):
        d = Deduper(1.0, size=2)
        self.assertTrue(d.accept("a", 0))
        self.assertTrue(d.accept("b", 0.1))
        self.assertTrue(d.accept("c", 0.2))
        self.assertTrue(d.accept("a", 0.3))

    def test_disabled(self):
        d = Deduper(0)
        self.assertTrue(d.accept("a", 0))
        self.assertTrue(d.accept("a", 0))


if __name__ == "__main__":
    unittest.main()
