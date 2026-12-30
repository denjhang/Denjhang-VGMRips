"""Synthetic GAX voices and the title editor."""

import itertools
import struct
import sys
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
sys.path.insert(0, str(KIT))
import gba_iridion as gax


class IridionTest(unittest.TestCase):
    def test_title_selection(self):
        combinations = {gax.title_channels(p) for p in itertools.product(range(4), repeat=4)}
        self.assertEqual(len(combinations), 256)
        self.assertIn((0, 4, 5, 12, 16), combinations)
        self.assertIn((3, 10, 11, 15, 19), combinations)
        self.assertEqual(set(itertools.chain.from_iterable(combinations)), set(range(20)))
        with self.assertRaises(ValueError):
            gax.title_channels((1, 2, 3, 4))
        with self.assertRaises(ValueError):
            gax.title_channels((-1, 2, 3, 0))

    def test_oversampling_keeps_original_points(self):
        original = bytes([230, 240, 0, 64, 99, 1])
        converted, loop = gax.stretch(original, 2, 4)
        self.assertEqual(converted[::4], original)
        self.assertEqual(loop, 8)

    def test_unsigned_pcm_and_shared_subranges(self):
        pcm = bytes([0, 64, 128, 192, 255])
        self.assertEqual(gax.resize(pcm, 0), bytes([128, 192, 0, 64, 127]))
        self.assertEqual(gax.resize(pcm, 2)[::4], gax.resize(pcm, 0))
        w = gax.YmzWriter()
        w.note_on(0, 0, pcm, 1, 14000, 0.5, 0.5, offset=2, end=4)
        w.note_on(20, 0, pcm, 2, 14000, 0.5, 0.5, offset=3, end=5)
        self.assertEqual(w.sample_count, 1)
        with self.assertRaises(ValueError):
            w.note_on(25, 0, pcm, None, 14000, 0.5, 0.5, offset=4, end=4)

    def test_reflected_tail(self):
        source = bytes([128, 132, 136, 140, 144])
        events = [(0, 0, gax.ROM, gax.ROM+5, 0, 3, 127, 2048, True)]
        data = dict(channels=1, block=352, loop=0, end=40, events=events)
        raw, cents = gax.encode(source, data)
        self.assertLess(cents, 10)
        self.assertEqual(struct.unpack_from("<I", raw, 0x107)[0], 8)
        self.assertEqual(raw[0x10f:0x117], bytes([0, 4, 8, 12, 16, 16, 12, 8]))
