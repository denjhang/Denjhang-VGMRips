"""Synthetic GBA MMIO sequences for the Game Boy PSG adapter."""

import runpy
import unittest
from pathlib import Path

GbaPsg = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/vgmkit/gba_psg.py")
)["GbaPsg"]


class PsgTest(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.psg = GbaPsg(self)
        self.write(0x84, 0x8F, 2)
        self.write(0x80, 0xA90EFF77, 4)

    def dmg(self, t, reg, value):
        self.events.append((t, reg, value))

    def write(self, offset, value, size=1, t=0):
        self.psg.write(t, 0x04000000 + offset, size, value)

    def test_pcm_only(self):
        for offset in (0x63, 0x69, 0x79):
            self.write(offset, 8)
        for offset in (0x65, 0x6D, 0x7D):
            self.write(offset, 0x80)
        self.write(0xA0, 0xABCD1234, 4)
        self.write(0x88, 0x201, 2)
        self.assertEqual(self.events, [])
        self.assertEqual(self.psg.triggers, 0)

    def test_mapping_and_retrigger(self):
        self.write(0x60, 0xF0800008, 4)
        self.write(0x64, 0x8203, 2, 100)
        self.assertEqual(self.events[0], (100, 22, 0x80))
        self.assertIn((100, 20, 0x77), self.events)
        self.assertIn((100, 21, 0xFF), self.events)
        self.assertEqual(self.events[-2:], [(100, 3, 3), (100, 4, 0x82)])
        self.write(0x68, 0xFFFFF080, 4, 200)
        self.write(0x6C, 0x8212, 2, 200)
        self.write(0x6D, 0x82, 1, 200)
        self.assertEqual(self.events[-5:], [
            (200, 6, 0x80), (200, 7, 0xF0), (200, 8, 0x12),
            (200, 9, 0x82), (200, 9, 0x82),
        ])
        self.write(0x78, 0xF080, 2, 300)
        self.write(0x7C, 0x8015, 2, 300)
        self.assertEqual(self.events[-2:], [(300, 18, 0x15), (300, 19, 0x80)])
        self.write(0x79, 8, t=400)
        self.write(0x7D, 0x80, t=400)
        self.assertEqual(self.events[-1], (400, 19, 0x80))
        self.assertEqual(self.psg.channel_triggers, [1, 2, 0, 1])

    def test_wave_bank(self):
        self.write(0x70, 0x40)
        self.write(0x90, 0x01234567, 4)
        self.write(0x70, 0)
        self.write(0x73, 0x20)
        self.write(0x70, 0x80)
        self.write(0x74, 0x8590, 2)
        self.assertEqual(self.psg.channel_triggers, [0, 0, 1, 0])
        wave = [value for _, reg, value in self.events if reg >= 0x20]
        self.assertEqual(wave, [0x67, 0x45, 0x23, 1] + [0] * 12)
        self.assertEqual(self.events[-3:], [(0, 10, 0x80), (0, 13, 0x90), (0, 14, 0x85)])
        count = len(self.events)
        self.write(0x90, 0xFF, t=200)
        self.assertEqual(len(self.events), count)
        self.write(0x70, 0xC0, t=300)
        self.assertIn((300, 0x20, 0xFF), self.events)
        self.assertEqual(self.events[-1], (300, 14, 0x85))

    def test_long_wave(self):
        self.write(0x90, 0xFFFF, 2)
        self.write(0x73, 0x80)
        self.write(0x70, 0xE0)
        self.write(0x74, 0x8632, 2)
        self.assertIn((0, 0x20, 0xDD), self.events)
        self.assertIn((0, 12, 0x20), self.events)
        self.assertEqual(self.events[-2:], [(0, 13, 0x64), (0, 14, 0x84)])
        self.assertTrue(self.psg.warnings)

    def test_power_and_mixer(self):
        self.write(0x62, 0x8000F080, 4)
        self.write(0x82, 0)
        self.assertEqual(self.events[-1], (0, 20, 0x11))
        self.write(0x84, 0)
        self.write(0x62, 0x8000F080, 4)
        self.assertEqual(self.events[-1], (0, 22, 0))
        self.write(0x84, 0x80)
        self.write(0x65, 0x80)
        self.assertEqual(self.psg.triggers, 1)


if __name__ == "__main__":
    unittest.main()
