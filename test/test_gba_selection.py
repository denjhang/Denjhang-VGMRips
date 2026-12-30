"""Offline checks of the GBA selection and early GAX voice conversion."""

import gzip
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
sys.path.insert(0, str(KIT))
import gba_iridion3d as g
import gba_mother_extra as bonus
import gba_selection as selection


class EarlyGaxTests(unittest.TestCase):
    @staticmethod
    def row(bank, step=1024):
        voice = (g.ROM, bank << 11, 64, 192, step, 1, 0, 0, 16, bank, 0, 1, 1)
        return (0, 0, {0: voice}, [bank << 11])

    def test_moving_wave_uses_one_rom_and_separate_song_loop(self):
        rows = [self.row(0), self.row(16), self.row(32), self.row(48)]
        raw, cents = g.encode(bytes(range(64)), (1, 448, 1, rows), 2)
        self.assertLess(cents, 8)
        self.assertEqual(struct.unpack_from("<I", raw, 32)[0], g.ticks(4)-g.ticks(1))
        # 13.4 kHz doubles to use a larger FNUM. All four windows share this wave.
        self.assertEqual(struct.unpack_from("<I", raw, 0x107)[0], 128)
        single, _ = g.encode(bytes(range(64)), (1, 448, 1, rows), 21)
        self.assertEqual(struct.unpack_from("<II", single, 28), (0, 0))
        with self.assertRaises(ValueError):
            g.encode(bytes(range(64)), (1, 448, None, rows), 2)

    def test_signed_samples_and_reverse_loop(self):
        pcm = bytes([250, 1, 2, 3, 4])
        bank, loop = g.instrument(pcm, (g.ROM, 5, 2, True), 0)
        self.assertEqual(bank, pcm + bytes([4, 3, 2]))
        self.assertEqual(loop, 2)
        wave, _ = g.instrument(pcm, (g.ROM, 5, None, False), -1)
        self.assertEqual(wave, bytes([254, 2, 4]))

    def test_large_slide_retains_position(self):
        events = g.attacks([self.row(16, 200), self.row(16, 9500)], 448)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[1][2][1], 16)
        for t, ch, patch, hz, gain in events:
            self.assertLessEqual(hz * patch[2], 65536)
            self.assertGreaterEqual(hz * patch[2], 12500)


class SelectionTests(unittest.TestCase):
    def test_membership(self):
        catalog = json.loads((KIT / "gba_se_packs.json").read_text("utf8"))
        main = selection.FIRST + selection.SECOND
        self.assertEqual(len(set(main)), 34)
        self.assertFalse(set(main) & set(selection.EXTRAS))
        self.assertEqual(sum(catalog[g]["count"] for g in main), 1937)
        self.assertEqual(sum(catalog[g]["count"] for g in selection.EXTRAS), 496)
        self.assertEqual(catalog[bonus.GAME]["count"], len(bonus.TITLES))

    def test_detects_loose_changes(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "Test"
            folder.mkdir()
            archive = Path(d) / "Test.zip"
            (folder / "Test.m3u").write_bytes(b"01 Cue.vgm\r\n")
            (folder / "01 Cue.vgm").write_bytes(b"sound")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Test.m3u", b"01 Cue.vgz\r\n")
                z.writestr("01 Cue.vgz", gzip.compress(b"sound"))
                for ext in (".txt", ".png"):
                    (folder / ("Test" + ext)).write_bytes(b"attachment")
                    z.writestr("Test" + ext, b"attachment")
            entry = {"folder": "Test", "count": 1}
            self.assertEqual(selection.compare(folder, archive, entry, lambda z: ("Test", 1)),
                             ["Test/01 Cue.vgm\r\n"])
            (folder / "01 Cue.vgm").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                selection.compare(folder, archive, entry, lambda z: ("Test", 1))
