"""The source archives are optional. The encoder tests use synthetic data only."""

import json
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "vgmkit"))
import gba_castlevania as cv
import gba_sappy as s


class CastlevaniaTests(unittest.TestCase):
    def test_catalog(self):
        names = json.loads(Path(cv.__file__).with_name("castlevania_titles.json").read_text("utf8"))
        self.assertEqual({code: len(v) for code, v in names.items()}, {"A2CE": 30, "AAME": 20, "ACHE": 31})
        self.assertEqual(names["A2CE"]["2"], "荒城回廊")
        self.assertEqual(names["AAME"]["1"], "鎮魂歌")
        self.assertEqual(set(names), {driver.code for driver in cv.DRIVERS.values()})

    def test_stream_loop(self):
        data = {"positions": [1] * 3900,
                "pcm": [(t, ch, s.ROM, 1, 1, 1) for t in (0, 1920, 3840) for ch in (0, 1)]}
        self.assertEqual(cv.boundaries("AAME", 1, data), (0, 1920))
        data["pcm"].pop(2)
        with self.assertRaises(ValueError):
            cv.boundaries("AAME", 1, data)

    def test_harmony_fast_loops(self):
        wave, loop = cv.reduce_loop(bytes([255, 254, 1, 2] * 3), 4, 8)
        self.assertEqual((loop, len(wave), wave[loop]), (1, 2, 0))
        for size, start, divisor in ((69, 18, 3), (159, 57, 3), (3068, 204, 8)):
            wave, loop = cv.reduce_loop(bytes(size), start, divisor)
            self.assertEqual((len(wave) - loop) * divisor, size - start)
        with self.assertRaises(ValueError):
            cv.reduce_loop(bytes(20), 3, 2)

    def test_low_pcm_notes_keep_source_points_and_loop(self):
        original = bytes((128, 255, 127, 99))
        rom = struct.pack("<HHIII", 0, 0x4000, 1024 * 4000, 2, 4) + original
        pcm = [(0, 0, s.ROM, 1 << 23, 55, 10), (1, 0, -1, 1 << 24, 21, 40),
               (2, 0, 0, 0, 0, 0), (3, 0, s.ROM, 1 << 25, 2, 20)]
        bank, data = cv.pitch_bank(rom, {"rate": 4000, "pcm": pcm}, 4)
        attack, bend, off, high = data["pcm"]
        expanded, loop, _ = s.wave(bank, attack[2])
        self.assertEqual(expanded[::4], original)
        self.assertEqual(loop, 8)
        self.assertEqual((attack[3], bend[3]), (1 << 25, 1 << 26))
        self.assertEqual(off, pcm[2])
        self.assertEqual(s.wave(bank, high[2])[:2], (original, 2))

    def test_local_archives_if_present(self):
        source = ROOT / "local/roms/GBA"
        if not all(any(source.glob(game + "*.7z")) for game, *_ in cv.GAMES.values()):
            self.skipTest("No local Castlevania GSF sets")
        from tempfile import TemporaryDirectory
        import subprocess

        for code, (game, *_) in cv.GAMES.items():
            with TemporaryDirectory() as folder:
                archive = next(source.glob(game + "*.7z"))
                subprocess.run(["tar", "-xf", str(archive), "-C", folder,
                                "*.gsflib", "!playlist.m3u", "*.minigsf"], check=True)
                lib = next(Path(folder).glob("*.gsflib"))
                driver, _ = cv.library(lib)
                self.assertEqual(code, driver.code)
                rows = list(cv.tracks(lib))
                self.assertEqual(rows[-1][3], "30" if code == "A2CE" else "99")
                if code == "ACHE":
                    self.assertEqual([r[3] for r in rows if r[1] >> 16], ["02a", "02b", "22"])
                    self.assertEqual([r[3] for r in rows if r[3].startswith("20")], ["20a", "20b", "20c"])
                if code == "AAME":
                    self.assertEqual([row[1] for row in rows[:2]], [0xC0001, 0xC0002])
