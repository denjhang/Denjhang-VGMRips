import json
import math
from pathlib import Path
import struct
import sys
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts" / "vgmkit"
sys.path.insert(0, str(SCRIPTS))
import gba_vacation as mv


class VacationTest(unittest.TestCase):
    def test_song_numbers(self):
        titles = json.loads((SCRIPTS / "vacation_titles.json").read_text("utf8"))
        self.assertEqual(len(titles), 40)
        self.assertEqual({row[0] for row in titles}, set(range(32, 76)) - {49, 50, 63, 64})
        self.assertTrue(all(en.isascii() and ja for _, en, ja in titles))

    def test_timer_rates(self):
        for periods in ((768, 1536, 2172), (256, 384, 512), (7298, 1024)):
            rates = [16777216 / p for p in periods]
            step = mv.clock_for(rates) / (384 * 256)
            for rate in rates:
                self.assertLessEqual(rate, step * 512)
                self.assertLess(abs(1200 * math.log2(round(rate / step) * step / rate)), 10)

    def test_combined_period(self):
        data = dict(stopped=False, frames=600, song=54, pcm=[], psg=[],
                    jumps={2: [224, 320, 416], 9: [344, 536]})
        self.assertEqual(mv.lengths(data), (mv.ticks(153), mv.ticks(345)))
        data["jumps"][2][-1] += 2
        with self.assertRaises(ValueError):
            mv.lengths(data)

    def test_exclusive_stop_and_first_word(self):
        start = mv.ROM + 12
        header = struct.pack("<III", start, start + 8, start + 4)
        sample = b"\x11\x22\x33\x44\x55\x66\x77\x00"
        data = dict(song=31, stopped=True, frames=9, peak=1, psg=[],
                    pcm=[(0, 0, start, start + 8, start + 4, 16384, 170, 170)])
        raw, info = mv.encode(header + sample, data)
        self.assertEqual(info["chips"], ["YMZ280B"])
        self.assertEqual(raw[0x10f:0x117], sample)
        self.assertIsNone(info["loop"])


if __name__ == "__main__":
    unittest.main()
