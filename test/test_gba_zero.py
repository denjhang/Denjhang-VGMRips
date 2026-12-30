"""Synthetic dual-chip checks and Mega Man Zero playlist metadata."""

import json
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

KIT = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
sys.path.insert(0, str(KIT))
import gba_zero as zero


class ZeroTest(unittest.TestCase):
    def test_titles_and_regional_endings(self):
        titles = json.loads((KIT / "zero_titles.json").read_text("utf8"))
        self.assertEqual(set(titles), set(zero.GAMES))
        self.assertEqual(set(zero.DRIVERS), set(zero.LIBRARIES))
        for code, total in (("ARZJ", 28), ("A62E", 39), ("BZ3J", 40), ("B4ZP", 35)):
            rows = titles[code]
            self.assertEqual(len(rows), total)
            self.assertTrue(all(title for _, title in rows))
            self.assertEqual(len({n for n, _ in rows}), total - (code == "B4ZP"))
        self.assertEqual([n for n, _ in titles["B4ZP"][-2:]], [160, 160])
        self.assertNotEqual(zero.DRIVERS["B4ZP"].patch, zero.DRIVERS["B4ZJ"].patch)
        self.assertNotEqual(titles["B4ZP"][-1][1], titles["B4ZP"][-2][1])

    def test_one_pass_tag_gets_a_second_pass(self):
        with patch.object(zero, "trace") as trace:
            zero.capture(b"", "BZ3J", 161, {"length": "0:17"})
            self.assertEqual(trace.call_args.args[3], 45)
            self.assertTrue(trace.call_args.kwargs["stop_on_idle"])
            zero.capture(b"", "A62E", 161, {"length": "2:45"})
            self.assertGreater(trace.call_args.args[3], 165)

    def test_dual_volume_and_key_on(self):
        rom = struct.pack("<HHIII", 0, 0x4000, 16384 * 1024, 0, 4) + bytes([1, 2, 1, 0])
        voice = (0, 0, zero.ROM, 1 << 23, 100, 90)
        data = dict(positions=[1, 0, 0], peak=1, rate=16384, reverb=30, pcm=[voice],
                    psg=[], channels=12)
        task = (Path("dummy"), "ARZJ", 1, {"game": "Test"}, "01 A", "A")
        with patch.object(zero, "library", return_value=rom), patch.object(
                zero, "capture", return_value=data):
            first = zero.convert(task)[5]
            data["pcm"].append((0, 11, *voice[2:]))
            second = zero.convert(task)[5]
        self.assertEqual((second[0x7C] - first[0x7C]) % 256, 32)
        self.assertEqual(struct.unpack_from("<I", first, 0x68)[0] | 0x40000000,
                         struct.unpack_from("<I", second, 0x68)[0])
        self.assertIn(b"\xad\x0d\xd0", second)


if __name__ == "__main__":
    unittest.main()
