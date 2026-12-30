import json
from pathlib import Path
import struct
import sys
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts" / "vgmkit"
sys.path.insert(0, str(SCRIPTS))
import gba_rescue as rescue


class RescueTest(unittest.TestCase):
    def test_id_order(self):
        rows = json.loads((SCRIPTS / "rescue_titles.json").read_text("utf8"))
        self.assertEqual(len(rows), 91)
        self.assertEqual(len(set(row[0] for row in rows)), 91)
        self.assertEqual(rows[40][0], 22)
        self.assertEqual(rows[-1][0], 127)

    def test_signed_loop_interpolation(self):
        data, loop, mul, div = rescue.octave_sample(bytes([0x80, 0, 96]), 1, 1)
        self.assertEqual(data, bytes([0x80, 0xC0, 0, 48, 96, 48]))
        self.assertEqual((loop, mul, div), (2, 2, 1))

    def test_high_pitch_loop_ratio(self):
        pcm = bytes([8, 24, 40, 60, 80, 100, 120])
        data, loop, mul, div = rescue.octave_sample(pcm, 2, -1)
        self.assertEqual(data, bytes([16, 50, 90, 120]))
        self.assertEqual((loop, mul, div), (1, 3, 5))

    def test_pitch_bends_keep_one_wave(self):
        header = struct.pack("<HHIII", 0, 0x4000, 16384 << 10, 0, 8)
        events = [(0, 0, rescue.ROM, 1 << 22, 80, 80),
                  (1, 0, -1, 1 << 23, 90, 90), (2, 0, 0, 0, 0, 0)]
        buf, data = rescue.tune(header + bytes(range(8)), dict(pcm=events, rate=12000), 3)
        self.assertEqual(len(buf), 16 + 16)
        self.assertEqual([ev[2] for ev in data["pcm"]], [rescue.ROM, -1, 0])
        self.assertEqual([ev[3] for ev in data["pcm"]], [1 << 23, 1 << 24, 0])

    def test_long_ambience(self):
        length = round(630 * rescue.FPS)
        positions = list(range(1, length + 1))
        intro = 23
        tags = dict(length="10:30")
        data = dict(positions=positions + positions[intro:intro+600])
        self.assertEqual(rescue.loop_bounds(data, 77, tags), (intro+1, length+1))
        self.assertEqual(rescue.loop_bounds(dict(positions=positions), 77, tags), (None, length))


if __name__ == "__main__":
    unittest.main()
