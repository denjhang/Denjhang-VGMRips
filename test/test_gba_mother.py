"""Mother 3 metadata, archive and VGM checks."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "vgmkit"))
import gba_mother as mother


class MotherTests(unittest.TestCase):
    def test_titles_and_extras(self):
        jp = json.loads(Path(mother.__file__).with_name("mother_titles.json").read_text("utf8"))
        self.assertEqual(list(jp), [f"{n:03}" for n in (*range(1, 251), *range(901, 927))])
        self.assertEqual(jp["001"], "はじめよう!")
        self.assertTrue(all(jp.values()))
        self.assertIn("心臓", jp["920"])

    def test_gain_preserves_balance(self):
        def gain(chips):
            raw = bytearray(0x100)
            raw[0x7C] = 216
            mother.adjust_gain(raw, chips)
            return raw[0x7C]

        self.assertEqual(gain(0), 216)
        self.assertEqual((gain(2) - gain(1)) % 256, 32)

    def test_high_notes_preserve_duration_and_lower_notes(self):
        from unittest.mock import patch

        addr = 0x083C67E0
        pcm = bytes([128, 132, 136, 140, 2, 4, 6, 8])
        events = [(0, 0, addr, 378004, 12, 0), (1, 0, -1, 378004, 8, 0),
                  (1, 1, addr, 189002, 8, 0), (2, 0, 0, 0, 0, 0),
                  (3, 0, addr, 112381, 9, 0)]
        with patch.object(mother.s, "wave", return_value=(pcm, 4, 15768)):
            bank, adj = mother.high_notes(b"", {"pcm": events, "rate": 1 << 23})
        data, start, rate = mother.s.wave(bank, adj["pcm"][0][2])
        self.assertEqual((data, start, rate), (bytes([134, 5]), 1, 3942))
        self.assertEqual(adj["pcm"][0][3], 94501)
        self.assertEqual(adj["pcm"][1][3], 94501)
        self.assertEqual(adj["pcm"][2:], events[2:])

    def test_original_playlist_when_available(self):
        from tempfile import TemporaryDirectory
        import subprocess

        archive = next((ROOT / "local/roms/GBA").glob("Mother 3 (2006-04-20)*.7z"), None)
        if archive is None:
            self.skipTest("Original Mother 3 GSF set unavailable")
        with TemporaryDirectory() as temp:
            subprocess.run(["tar", "-xf", str(archive), "-C", temp, mother.LIBRARY,
                            "!playlist.m3u", "*.minigsf"], check=True)
            tasks = mother.tracks(Path(temp))
            self.assertEqual(len(tasks), 276)
            self.assertEqual(tasks[30][1], "031 What")
            self.assertEqual(tasks[30][3]["title"], "What?")
            self.assertEqual(tasks[269][2], 1939)
            self.assertEqual(len(set(task[2] for task in tasks)), 276)
