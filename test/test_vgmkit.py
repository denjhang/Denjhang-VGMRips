"""Metadata tests use a silent VGM fixture. No game image is required."""

import gzip
import io
import runpy
import struct
import unittest
import zipfile
from pathlib import Path

kit = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/vgmkit/__main__.py")
)
package_txt = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/vgmkit/package_txt.py")
)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.fields = [
            "Fixture",
            "無音",
            "Game",
            "",
            "System",
            "",
            "Artist",
            "",
            "2026",
            "Tester",
            "",
        ]
        header = bytearray(64)
        header[:4] = b"Vgm "
        struct.pack_into("<I", header, 8, 0x150)
        struct.pack_into("<I", header, 52, 12)
        self.blob = kit["tag"](header + b"\x66", self.fields)

    def test_catalog(self):
        sets = kit["catalog"]
        self.assertEqual(len(sets), 36)
        self.assertEqual(sum(len(p["tracks"]) for p in sets.values()), 762)
        for key, item in sets.items():
            for i, tr in enumerate(item["tracks"], 1):
                width = max(2, len(str(len(item["tracks"]))))
                self.assertTrue(tr["filename"].startswith(f"{i:0{width}d} "))
                self.assertEqual(len(tr["gd3"]), 11)
                if key != "If (OPLL Arrangements)":
                    self.assertNotIn("denjhang", tr["gd3"][6].lower())
                self.assertRegex(tr["sha256"], "^[0-9a-f]{64}$")
        for t in sets["lag"]["tracks"]:
            self.assertIn("Tiny Yarou", t["gd3"][6])

    def test_timer_song_order(self):
        for game, count, startup in [("touhou4", 23, 23), ("touhou5", 108, 17)]:
            tracks = kit["catalog"][game]["tracks"]
            self.assertEqual(sorted(t["id"] for t in tracks), list(range(1, count + 1)))
            self.assertEqual([t["id"] for t in tracks[:3]], [startup, 18, 1])
            self.assertTrue(all(t["gd3"][1] and "MADevil" in t["gd3"][6] for t in tracks))
        kots = kit["catalog"]["kots"]["tracks"]
        self.assertEqual(sorted(t["id"] for t in kots), [*range(1, 7), *range(8, 16)])

    def test_historical_archives(self):
        sets = kit["historical"]
        self.assertEqual(len(sets), 10)
        self.assertEqual(sum(x["count"] for x in sets.values()), 123)
        for entry in sets.values():
            self.assertIn(entry["playlist"], entry["members"])
            self.assertEqual(sum(n.endswith(".vgz") for n in entry["members"]), entry["count"])

    def test_historical_attachments_are_pinned(self):
        sets = kit["historical"]
        data = {"game.txt": b"original", "game.m3u": b"01.vgz\r\n", "01.vgz": gzip.compress(self.blob)}
        sets["test"] = dict(count=1, members={k: kit["sha"](v) for k, v in data.items()})
        self.addCleanup(sets.pop, "test")
        for valid in (True, False):
            with zipfile.ZipFile(io.BytesIO(), "w") as z:
                for name, b in data.items():
                    z.writestr(name, b if valid or name != "game.txt" else b"other")
                if valid:
                    self.assertEqual(kit["verify"](z), ("test", 1))
                else:
                    with self.assertRaises(ValueError):
                        kit["verify"](z)

    def test_package_text(self):
        a, b = bytearray(64), bytearray(64)
        struct.pack_into("<III", a, 24, 60 * 44100, 0, 30 * 44100)
        struct.pack_into("<III", b, 24, 2 * 44100, 0, 0)
        tracks = [("01 Loop.vgz", a), ("02 Jingle.vgz", b)]
        data = package_txt["render"]("kots", "Flame Zapper Kotsujin MD", tracks)
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        header, notes = data.decode("ascii").split("\r\nNotes:\r\n")
        self.assertIn("XGM2", notes)
        self.assertIn("Package history:", notes)
        self.assertNotIn("XGM2", header)
        self.assertIn("01 Loop                             1:00   0:30", header)
        self.assertIn("02 Jingle                           0:02   -", header)
        self.assertIn("Total Length                        1:02   1:32", header)
        self.assertEqual(
            [line.split(":")[0] for line in header.splitlines()[4:] if ": " in line],
            ["Game name", "System", "Music hardware", "Music author", "Game developer",
             "Game publisher", "Game release date", "Package created by", "Package version"],
        )

    def test_game_gear_capture_metadata(self):
        for key in ("ffs", "gga3"):
            tracks = kit["catalog"][key]["tracks"]
            self.assertEqual(len({t["id"] for t in tracks}), 17)
            for track in tracks:
                self.assertGreater(track["frames"], 0)
                self.assertTrue(-1 <= track["loop_frame"] < track["frames"])
        ryo = kit["catalog"]["ffs"]["tracks"][12]
        self.assertEqual(ryo["id"], 6)
        self.assertEqual(ryo["frames"] - ryo["loop_frame"], 3568)

    def test_screenshot_policy_and_extras(self):
        track = dict(filename="01 Fixture.vgz", sha256=kit["sha"](self.blob), gd3=self.fields)
        catalog = kit["catalog"]
        entry = dict(folder="Test", tracks=[track], extras={"notes.txt": kit["sha"](b"OK")})
        catalog["optional"] = entry
        self.addCleanup(catalog.pop, "optional")
        for notes, png, expected in [(b"OK", True, False), (b"OK", False, True), (b"bad", False, False)]:
            entry["screenshot"] = png
            with zipfile.ZipFile(io.BytesIO(), "w") as z:
                z.writestr("notes.txt", notes)
                z.writestr("test.m3u", "01 Fixture.vgz\n")
                z.writestr(track["filename"], gzip.compress(self.blob))
                if expected:
                    self.assertEqual(kit["verify"](z), ("Test", 1))
                else:
                    with self.assertRaises(ValueError):
                        kit["verify"](z)

    def test_metadata_and_gzip(self):
        for data in (self.blob, gzip.compress(self.blob)):
            self.assertEqual(kit["decode"](data), (self.blob, self.fields))
        with self.assertRaises(ValueError):
            kit["decode"](self.blob[:-1])

    def test_release_integrity(self):
        track = {
            "filename": "01 Fixture.vgz",
            "sha256": kit["sha"](self.blob),
            "gd3": self.fields,
        }
        catalog = kit["catalog"]
        catalog["fixture"] = {"folder": "Test", "tracks": [track]}
        self.addCleanup(catalog.pop, "fixture")
        for good in (True, False):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as z:
                z.writestr("test.png", b"\x89PNG\r\n\x1a\n")
                z.writestr("test.txt", "Test")
                z.writestr("test.m3u", track["filename"] + "\r\n")
                data = bytearray(self.blob)
                if not good:
                    data[24] ^= 1
                z.writestr(track["filename"], gzip.compress(data))
            with zipfile.ZipFile(out) as z:
                if good:
                    self.assertEqual(kit["verify"](z), ("Test", 1))
                else:
                    with self.assertRaises(ValueError):
                        kit["verify"](z)


if __name__ == "__main__":
    unittest.main()
