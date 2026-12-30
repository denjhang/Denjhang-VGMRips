"""Capcom GSF metadata, player entry points and a synthetic ten-voice conversion."""

import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

KIT = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
sys.path.insert(0, str(KIT))
import gba_capcom as cap


class CapcomTest(unittest.TestCase):
    def test_ids_and_sources(self):
        counts = {"AFFE": 19, "A6ME": 28, "A89E": 16, "AREE": 22,
                  "A3XE": 36, "B4WE": 34, "BRBJ": 35, "BR5J": 37}
        self.assertEqual(set(cap.SETS), set(counts))
        self.assertEqual(set(cap.GAMES), set(cap.DRIVERS))
        for code, expected in counts.items():
            driver, spec = cap.DRIVERS[code], cap.SETS[code]
            self.assertEqual(len(spec["songs"]), expected)
            self.assertEqual(len({song for song, _ in spec["songs"]}), expected)
            self.assertTrue(all(ja and song < 1 << (8 * driver.width)
                                for song, ja in spec["songs"]))
            self.assertEqual(spec["playlist_sha256"] is None, code in ("A3XE", "BR5J"))
        self.assertEqual([x[0] for x in cap.SETS["AFFE"]["songs"][-3:]], [105, 101, 108])
        self.assertEqual(cap.SETS["A6ME"]["songs"][0][0], 383)

    def test_driver_variants(self):
        player = cap.CapcomPlayer.__new__(cap.CapcomPlayer)
        player.cpu = Mock()
        with patch.object(cap.Player, "_run") as run:
            player._run(0x080583FD)
            player.cpu.mem_map.assert_called_once_with(0, 4096)
            player._run(cap.DRIVERS["AREE"].routines[0])
            self.assertEqual(player.mixer, 0x03005C50 + 0x70)
            player.cpu.reg_read.return_value = 0x0814D2A4
            registers = SimpleNamespace(UC_ARM_REG_PC=1, UC_ARM_REG_R0=2)
            with patch.dict(sys.modules, {"unicorn.arm_const": registers}):
                player._run(cap.DRIVERS["BRBJ"].routines[1], 17)
                player.cpu.reg_write.assert_called_once_with(2, 17)
                player.cpu.emu_start.assert_called_once_with(0x0814D287, 0x0814D2A4,
                                                            count=300_000)
                player.cpu.reg_read.return_value = 0
                with self.assertRaises(ValueError):
                    player._run(cap.DRIVERS["BRBJ"].routines[1], 17)
            self.assertEqual(run.call_count, 2)

    def test_second_chip(self):
        rom = struct.pack("<HHIII", 0, 0x4000, 16384 * 1024, 0, 4) + b"\1\2\1\0"
        pcm = [(0, i, cap.ROM, 1 << 23, 100, 90) for i in range(10)]
        data = dict(positions=[1, 0, 0], peak=10, rate=16384, reverb=30,
                    pcm=pcm, psg=[], channels=10)
        task = (Path("lib"), "A89E", 1, {"game": "Test"}, "01 A", "A")
        with patch.object(cap, "library", return_value=rom), patch.object(
                cap, "capture", return_value=data):
            *_, dual, report = cap.convert(task)
            data["pcm"] = pcm[:8]
            data["peak"] = 8
            *_, single, _ = cap.convert(task)
        self.assertEqual(report["ymz_chips"], 2)
        self.assertEqual(report["samples"], 2)  # One copy on each YMZ280B.
        self.assertEqual(report["pcm_key_ons"], 10)
        self.assertEqual((dual[0x7C] - single[0x7C]) % 256, 32)
        self.assertTrue(struct.unpack_from("<I", dual, 0x68)[0] & 0x40000000)

    def test_silent_wait(self):
        tags = {"fade": "1", "length": "2.217"}
        data = dict(positions=list(range(750)), pcm=[(127, 0, 0, 0, 0, 0)], psg=[])
        self.assertEqual(cap.limits(data, tags), (None, 135))
        data["pcm"] = [(127, 0, -1, 64, 12, 23)]
        with self.assertRaises(ValueError):
            cap.limits(data, tags)

    def test_directory_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("Mega Man Battle Network [Rockman EXE].7z",
                         "Mega Man Battle Network 2 [Rockman EXE 2].7z",
                         "Mega Man Zero [Rockman Zero].7z", "Final Fight One (2001).7z"):
                (folder / name).touch()
            with patch.object(cap, "build_one", side_effect=lambda p, *_: (p.name, {})):
                self.assertEqual(list(cap.build(folder, folder, None, 1)),
                                 ["Final Fight One (2001).7z",
                                  "Mega Man Battle Network [Rockman EXE].7z"])
            with self.assertRaises(ValueError):
                cap.build(folder, folder, None, 0)


if __name__ == "__main__":
    unittest.main()
