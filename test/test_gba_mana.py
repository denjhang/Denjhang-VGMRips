"""Synthetic Brownie Brown channel events and loop timing."""

import json
import struct
import sys
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
sys.path.insert(0, str(KIT))
import gba_mana as mana


class ManaTest(unittest.TestCase):
    def test_sample_bounds(self):
        start = mana.ROM + 12
        stop = start + 4
        pcm = b"\x00\x40\x00\xc0"
        for loop, expected in ((start + 1, 1), (stop, None)):
            rom = struct.pack("<III", start, stop, loop) + pcm
            self.assertEqual(mana.sample(rom, start, stop, loop), (pcm, expected))
            with self.assertRaises(ValueError):
                mana.sample(rom, start, stop + 1, loop)
            with self.assertRaises(ValueError):
                mana.sample(rom, start, stop, start - 1)

    def test_native_octaves_and_retrigger(self):
        start = mana.ROM + 12
        rom = struct.pack("<III", start, start+4, start) + bytes([0, 1, 0, 255])
        events = [(t, 0, start, start+4, start, hz, 128, 128)
                  for t, hz in enumerate([*mana.RATES.values(), 2048])]
        data = dict(song=90, frames=6, stopped=True, pcm=events, psg=[], peak=1)
        vgm, info = mana.encode(rom, data)
        self.assertEqual(info["samples"], 1)
        self.assertEqual(info["key_ons"], 5)
        self.assertEqual(struct.unpack_from("<I", vgm, 0x68)[0], 12582912)
        self.assertEqual(vgm[0x10F:0x113], rom[12:])
        self.assertEqual(vgm.count(b"\x5d\x01\xd0"), 5)
        for fnum in (127, 63, 31, 15):
            self.assertIn(bytes([0x5D, 0, fnum]), vgm)

    def test_polyphonic_jump_timing(self):
        data = dict(song=14, frames=18000, stopped=False, pcm=[], psg=[],
                    jumps={8: [6076, 7324], 9: [5244, 5660], 10: [6908, 8988],
                           11: [6076, 6908], 12: [5679, 6511]})
        first, end = mana.lengths(data)
        self.assertEqual(first, mana.ticks(5245))
        self.assertEqual(end, mana.ticks(5245 + 12480))
        data["jumps"][8].append(7400)
        with self.assertRaisesRegex(ValueError, "Unstable jump"):
            mana.lengths(data)

    def test_skip_drifting_pulse_only_on_known_song(self):
        data = dict(song=1, frames=6200, stopped=False, pcm=[], psg=[],
                    jumps={0: [3330, 5827], 8: [3328, 5824]})
        self.assertEqual(mana.lengths(data), (mana.ticks(833), mana.ticks(3329)))
        data["jumps"][8] = [3328]
        with self.assertRaisesRegex(ValueError, "Missing second jump"):
            mana.lengths(data)

    def test_titles_cover_original_patch_ids(self):
        titles = json.loads((KIT / "mana_titles.json").read_text("utf8"))
        self.assertEqual({int(i) for i in titles}, {*range(1, 43), 90})
        self.assertFalse(set(mana.EXTRAS) & set(map(int, titles)))
        self.assertTrue(all(titles.values()))


if __name__ == "__main__":
    unittest.main()
