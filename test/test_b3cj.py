"""Story-order regression tests. The full ZIP check runs on local collections."""

import json
import runpy
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "scripts/vgmkit"
kit = runpy.run_path(str(KIT / "__main__.py"))
entry = kit["catalog"]["gba-b3cj"]
tracks = entry["tracks"]
game = tracks[0]["gd3"][2]
legacy = kit["historical"]["B3CJ_1.00"]
archive = ROOT / "VGM/ZIP/Game Boy Advance" / (entry["folder"].replace(" ", "_") + ".zip")


class StoryOrderTests(unittest.TestCase):
    def test_route_and_notes(self):
        ids = [tr["id"] for tr in tracks]
        self.assertEqual(ids[:20], [1, 31, 9, 6, 11, 32, 36, 29, 13, 38,
                                    27, 34, 35, 39, 4, 41, 40, 37, 5, 2])
        self.assertEqual(ids[20:29], [28, 18, 20, 16, 26, 33, 19, 14, 17])
        self.assertEqual(ids[29:39], [15, 21, 22, 23, 24, 25, 42, 7, 8, 3])
        self.assertEqual(ids[39:42], [10, 12, 30])
        self.assertEqual(ids[42:], [*range(901, 932), *range(951, 985), 115, 123, 267, 291])
        notes = runpy.run_path(str(KIT / "package_txt.py"))["gba_notes"]
        text = notes("B3CJ", game, "2005-12-08", [(t["filename"], bytes(64)) for t in tracks])
        self.assertNotIn(b"GSF playlist order", text)
        table = text.split(b"Original driver IDs for tracks 001-042\r\n")[1].split(b"\r\n\r\n")[0]
        self.assertEqual([int(n) for n in table.split()], ids[:42])

    def test_original_identity_by_song(self):
        # Independent of presentation order. Binds name, GD3 and decoded VGM
        # hash per driver ID to the published v0.5.0 catalog.
        rows = sorted((t["id"], t["sha256"], t["gd3"], t["filename"][4:]) for t in tracks)
        digest = kit["sha"](json.dumps(rows, ensure_ascii=False).encode())
        self.assertEqual(digest, "2b78a9a3b53a0c19b6cd43b7f1c321afd691d3984d6568a763cdc4e25d8b1901")
        self.assertEqual(legacy["members"][game + ".m3u"],
                         "4a47a77164ce5ee7f06561687c4a60d43b9788ea38ddd5aeaa892fb6970b774d")
        self.assertEqual(set(legacy["credit_revision"]), {game + ".txt"})

    @unittest.skipUnless(archive.is_file(), "Local B3CJ archive unavailable")
    def test_current_zip_and_original_vgz_bytes(self):
        with zipfile.ZipFile(archive) as package:
            self.assertEqual(kit["verify"](package), (entry["folder"], 111))
            for i, track in enumerate(tracks, 1):
                name = track["filename"]
                original = f"{track['id'] if i <= 42 else i:03d} " + name[4:]
                self.assertEqual(kit["sha"](package.read(name)), legacy["members"][original])
            self.assertEqual(kit["sha"](package.read(game + ".png")), legacy["members"][game + ".png"])
        sums = archive.with_name("SHA256SUMS.txt").read_text("utf8").splitlines()
        self.assertIn(kit["sha"](archive.read_bytes()) + "  " + archive.name, sums)
