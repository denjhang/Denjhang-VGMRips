"""Check FF Advance playlist alignment, titles, and the BIOS division helper."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "vgmkit"))
import gba_ff as ff


COUNTS = {"BFFE": 62, "BZ4J": 58, "BZ5J": 67, "BZ6J": 77}


class FinalFantasyTests(unittest.TestCase):
    def test_divide_signed_toward_zero(self):
        self.assertEqual(ff.signed_divide(17, 5), (3, 2, 3))
        self.assertEqual(ff.signed_divide(0xFFFFFFEF, 5), (0xFFFFFFFD, 0xFFFFFFFE, 3))
        self.assertEqual(ff.signed_divide(17, 0xFFFFFFFB), (0xFFFFFFFD, 2, 3))

    def test_track_alignment(self):
        titles = json.loads(Path(ff.__file__).with_name("ff_titles.json").read_text("utf8"))
        self.assertEqual({k: len(v) for k, v in titles.items()}, COUNTS)
        self.assertTrue(all(title for group in titles.values() for title in group))
        self.assertEqual(titles["BFFE"][35], "オープニング・テーマ")
        self.assertEqual(titles["BZ4J"][17], "哀しみのテーマ（後編）")
        self.assertEqual(titles["BZ5J"][36], "ビッグブリッヂの死闘")
        self.assertEqual(titles["BZ6J"][49], "ん？2")
        self.assertEqual(titles["BZ6J"][71], "妖星乱舞（4.2）")

    def test_gsf_sets_when_available(self):
        for code, game in ff.GAMES.items():
            with self.subTest(code=code), tempfile.TemporaryDirectory() as temp:
                archive = next((ROOT / "local/roms/GBA").glob(game.name + "*.7z"), None)
                if archive is None:
                    self.skipTest("Local " + code + " GSF set unavailable")
                subprocess.run(["tar", "-xf", str(archive), "-C", temp, "*.gsflib",
                                "!playlist.m3u", "*.minigsf"], check=True)
                lib = next(Path(temp).glob("*.gsflib"))
                self.assertEqual(ff.library(lib)[0], code)
                tasks = ff.tracks(lib)
                self.assertEqual(len(tasks), COUNTS[code])
                self.assertEqual(len({t[1] for t in tasks}), COUNTS[code])
                stems = [t[3] for t in tasks]
                self.assertEqual(stems, sorted(set(stems)))
                self.assertTrue(all("?" not in stem for stem in stems))
                if code == "BZ6J":
                    self.assertEqual(tasks[49][2]["title"], "What? 2")
                    self.assertIn("204 Forever Rachel", stems)
                if code == "BZ5J":
                    self.assertEqual(tasks[28][2]["title"], "What?")
                    self.assertEqual(stems[28], "129 What")

    def test_build_rejects_invalid_workers(self):
        for jobs in (0, 33):
            with self.assertRaises(ValueError):
                ff.build(ROOT, ROOT, None, jobs)

    def test_train_loop_preserves_channel_allocation(self):
        frames = [0] * 6 + list(range(90)) * 5
        data = {"positions": frames, "psg": [],
                "pcm": [(96, 1), (186, 2), (276, 1), (366, 2)]}
        self.assertEqual(ff.limits("BZ6J", 87, data), (96, 276))
        data["pcm"][-1] = (366, 1)
        with self.assertRaises(ValueError):
            ff.limits("BZ6J", 87, data)

    def test_overture_after_release(self):
        data = {"positions": [1] * 320, "psg": [(50,)],
                "pcm": [(0, 0, 100), (10, 0, -1), (200, 0, 0)]}
        self.assertEqual(ff.limits("BZ6J", 65, data), (None, 208))
        data["pcm"].pop()
        with self.assertRaises(ValueError):
            ff.limits("BZ6J", 66, data)
