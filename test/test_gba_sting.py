"""Playlist, loop and metadata checks without copyrighted input."""

import json
import sys
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
sys.path.insert(0, str(KIT))
import gba_sting as sting


class StingTest(unittest.TestCase):
    def test_catalog(self):
        data = json.loads((KIT / "sting_titles.json").read_text("utf8"))
        self.assertEqual(set(data), set(sting.GAMES))
        for code, size in (("BREJ", 37), ("BYUJ", 58)):
            rows = data[code]
            self.assertEqual(len(rows), size)
            ids = {r[0] for r in rows}
            self.assertEqual(len(ids), size)
            self.assertTrue(set(sting.GAMES[code].endings) <= ids)
            self.assertTrue(all(title and author in sting.ARTISTS for _, title, author in rows))
        self.assertEqual(data["BREJ"][14], [1, "練習あるのみ！", "SH"])
        self.assertEqual(data["BYUJ"][-1][0], 223)

    def test_more_than_two_cycles(self):
        sequence = list(range(5, 605))
        data = dict(positions=[1, 2, 3, 4] + sequence * 5, channels=8, pcm=[], psg=[])
        self.assertEqual(sting.bounds(data, False), (5, 605))
        with self.assertRaisesRegex(ValueError, "not finished"):
            sting.bounds(data, True)

    def test_short_and_finished(self):
        data = dict(positions=[1, 2, 3, 4], channels=8, pcm=[], psg=[])
        with self.assertRaisesRegex(ValueError, "Missing"):
            sting.bounds(data, False)
        data["positions"].extend([0] * 8)
        self.assertEqual(sting.bounds(data, True), (None, 12))


if __name__ == "__main__":
    unittest.main()
