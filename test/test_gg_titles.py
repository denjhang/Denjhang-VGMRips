"""Keep the six Game Gear releases tied to their verified native title screens."""
import gzip
import runpy
import struct
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
kit = runpy.run_path(str(ROOT / "scripts/vgmkit/__main__.py"))
GG = {e["folder"]: e for e in kit["catalog"].values()
      if e["folder"].endswith(" (Game Gear)")}


class GameGearTitles(unittest.TestCase):
    def test_catalog_requires_art(self):
        self.assertEqual(len(GG), 6)
        self.assertEqual(sum(len(e["tracks"]) for e in GG.values()), 73)
        for name, entry in GG.items():
            self.assertTrue(entry["screenshot"], name)
            game = name.removesuffix(" (Game Gear)")
            self.assertEqual(set(entry["extras"]), {game + ext for ext in (".m3u", ".png", ".txt")})

    def test_cannot_mark_missing_art_as_complete(self):
        fields = ["Silence", "", "Example", "", "Sega Game Gear", ""] + [""] * 5
        raw = kit["tag"](b"Vgm " + bytes(60) + b"\x66", fields)
        entry = dict(folder="Example (Game Gear)", screenshot=False,
                     tracks=[dict(filename="01 Silence.vgz", sha256=kit["sha"](raw), gd3=fields)])
        kit["catalog"]["missing-gg"] = entry
        self.addCleanup(kit["catalog"].pop, "missing-gg")
        files = {"Example.txt": b"", "Example.m3u": b"01 Silence.vgz\r\n",
                 "01 Silence.vgz": gzip.compress(raw)}
        with self.assertRaisesRegex(ValueError, "Expected one .png"):
            kit["release_zip"](files)

    def test_local_games(self):
        source = ROOT / "VGM/ZIP/Game Gear"
        if not source.exists():
            self.skipTest("Local Game Gear archives not present")
        seen = set()
        covers = {}
        for path in source.glob("*.zip"):
            with zipfile.ZipFile(path) as z:
                name, count = kit["verify"](z, forum=True)
                self.assertEqual(count, len(GG[name]["tracks"]))
                seen.add(name)
                files = {n: z.read(n) for n in z.namelist()}
            png, = [n for n in files if n.endswith(".png")]
            self.assertEqual(struct.unpack_from(">II", files[png], 16), (160, 144))
            data = files.pop(png)
            covers[name] = (png, data, files)
            with self.assertRaises(ValueError):
                kit["release_zip"](files)
            with self.assertRaises(ValueError):
                kit["release_zip"](files | {png: data + b"!"})
        self.assertEqual(seen, set(GG))
        for name, (png, data, files) in covers.items():
            other = next(b for key, (_, b, _) in covers.items() if key != name)
            self.assertNotEqual(data, other)
            with self.assertRaises(ValueError):
                kit["release_zip"](files | {png: other}, forum=True)
