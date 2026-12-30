"""C352 voice, register byte order, filter and ROM page tests."""

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/vgmkit"))
from c352 import C352Writer


class C352Test(unittest.TestCase):
    def test_registers_and_timing(self):
        w = C352Writer(48000)
        w.note_on(0, 31, bytes([1, 2, 3]), 1, 24000, 1, 0)
        w.update(400, 31, 12000, 0.25, 0.75)
        w.note_off(800, 31)
        b = w.finish(1000, 200)
        self.assertEqual(b[0x100:0x103], b"\x67\x66\x92")
        self.assertEqual(struct.unpack_from("<I", b, 0xDC)[0], 48000*288)
        self.assertEqual(b[0xD6], 72)
        self.assertEqual(struct.unpack_from("<I", b, 0x20)[0], 800)
        self.assertIn(bytes.fromhex("e100f8ff00"), b)
        self.assertIn(bytes.fromhex("e100fa8000"), b)
        self.assertIn(bytes.fromhex("e100fb4002"), b)
        self.assertIn(bytes.fromhex("e100fe0002"), b)
        self.assertIn(bytes.fromhex("e102020000"), b)
        self.assertEqual(w.max_pitch_error_cents, 0)

    def test_guard_and_page(self):
        w = C352Writer(44100)
        wave = bytes(65534)
        w.note_on(0, 0, wave, None, 16000, 0.5, 0.5)
        w.note_on(0, 1, wave, 1024, 8000, 0.5, 0.5)
        w.note_on(0, 2, b"abc", None, 8000, 0.5, 0.5)
        self.assertEqual(w.sample_count, 2)
        self.assertEqual(w.starts[b"abc"], 65536)
        self.assertEqual(w.events[0][2][2], 65534)
        self.assertEqual(w.events[1][2][2], 65533)
        self.assertEqual(w.events[2][2], (1, 0, 3, None))

    def test_range_checks(self):
        w = C352Writer(44100)
        for ch, loop, hz in [(32, 0, 1e4), (0, 4, 1e4), (0, None, 44100)]:
            with self.assertRaises(ValueError):
                w.note_on(0, ch, b"1234", loop, hz, 0.5, 0.5)
