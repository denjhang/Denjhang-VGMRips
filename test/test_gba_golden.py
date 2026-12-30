"""Camelot voice tests with no external game data."""

import json
import struct
import sys
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
sys.path.insert(0, str(KIT))
import gba_golden as golden


class GoldenTest(unittest.TestCase):
    def test_gsf_id_coverage(self):
        titles = json.loads((KIT / "golden_titles.json").read_text("utf8"))
        for code, count, first in (("AGSE", 58, 70), ("AGFE", 110, 40)):
            rows = titles[code]
            self.assertEqual((len(rows), rows[0][0]), (count, first))
            self.assertEqual(len({num for num, _, _ in rows}), count)
            self.assertTrue(all(en and en.isascii() and ja for _, en, ja in rows))

    def test_attack_and_release(self):
        rom = struct.pack("<HHIII", 0, 0x4000, 16384, 1, 5) + bytes(5)
        for sequel in (False, True):
            buf = bytearray(64)
            buf[:8] = bytes([128, 8, 127, 128, 255, 128, 128, 225])
            struct.pack_into("<I", buf, 36, golden.ROM)
            golden.advance_voice(buf, 0, rom, 8, 1, sequel)
            self.assertEqual((buf[0], buf[9]), (18, 255))
            self.assertEqual(struct.unpack_from("<I", buf, 24)[0], 1)
            buf[0] |= 64
            buf[9] = 128
            golden.advance_voice(buf, 0, rom, 8, 1, sequel)
            self.assertEqual(buf[9], 97 if sequel else 112)

    def test_oscillator_and_pitch(self):
        for kind in range(3):
            wave, loop, factor = golden.oscillator([128, kind, 96, 32, 64, 128], 440, 480, 100)
            self.assertEqual(loop, 0)
            self.assertLessEqual(factor * 64 * 480, 51200)
            self.assertGreater(max(memoryview(wave).cast("b")), 0)
            self.assertLess(min(memoryview(wave).cast("b")), 0)
        with self.assertRaises(ValueError):
            golden.oscillator([128, 3, 0, 0, 0, 0], 220, 220, 100)

    def test_two_echo_taps_and_a_single_rom(self):
        rom = struct.pack("<HHIII", 0, 0x4000, 16384, 1, 5) + bytes(range(1, 6))
        data = dict(rate=21024, peak=1, channels=8, stopped=True, psg=[], positions=[1]*12,
                    pcm=[(0, 0, golden.ROM, golden.ONE, 96, 32), (7, 0, 0, 0, 0, 0)])
        raw, stats = golden.encode(rom, data)
        self.assertEqual(stats["voices"], 24)
        self.assertEqual(stats["samples"], 1)
        self.assertEqual(struct.unpack_from("<I", raw, 0xDC)[0], 44100 * 288)
        for ch in (0, 8, 16):
            self.assertIn(struct.pack(">BHH", 0xE1, 8*ch+3, 0x4002), raw)
        self.assertEqual(raw.count(b"\x67\x66\x92"), 1)
