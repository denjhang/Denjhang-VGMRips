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
    def test_n64_release_catalog(self):
        spec = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/vgmkit/n64_catalog.py"))
        self.assertEqual(set(kit["n64_catalog"]), set(spec["SETS"]))
        for folder, entry in kit["n64_catalog"].items():
            game, _, count, names = spec["SETS"][folder]
            base = folder + " (Nintendo 64)"
            songs = entry["tracks"]
            self.assertEqual(len(songs), count)
            self.assertTrue(entry["require_gzip"])
            self.assertEqual(kit["sha"]("\n".join(t["filename"] for t in songs).encode("ascii")), names)
            self.assertEqual(entry["extras"][base + ".png"], spec["SCREENS"][folder][2])
            self.assertEqual(set(entry["extras"]), {base+ext for ext in (".png", ".m3u", ".txt")})
            for t in songs:
                self.assertEqual(t["gd3"][2], game)
                self.assertEqual(t["gd3"][4], "Nintendo 64")
                self.assertEqual(t["filename"], f"{t['id']:02} {t['gd3'][0]}.vgz")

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
        self.assertEqual(len(sets), 53)
        self.assertEqual(sum(len(p["tracks"]) for p in sets.values()), 1307)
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

    def test_compact_music_credits(self):
        for entry in kit["catalog"].values():
            for track in entry["tracks"]:
                for credit in track["gd3"][6:8]:
                    self.assertNotRegex(credit, r"[()（）\x00-\x1f\x7f]")
        for track in kit["catalog"]["Tempo Jr. (Game Gear)"]["tracks"]:
            self.assertEqual(track["gd3"][6:8], ["Hiroyuki Hamada, Keisuke Nishino"] * 2)
        for key in ("kots", "touhou4", "touhou5"):
            text = package_txt["render"](key, "Fixture", [("01 Test.vgz", self.blob)])
            header, notes = text.decode("ascii").split("Notes:", 1)
            self.assertNotIn("(", header.split("Music author:", 1)[1].split("Game developer:", 1)[0])
            self.assertIn("MADevil", notes)
            self.assertIn("I.C.KaZe" if key == "kots" else "Junya Ota", notes)

    def test_swordcraft_story_titles(self):
        entries = [kit["catalog"]["gba-" + code] for code in ("ab4j", "bskj", "b3cj")]
        self.assertEqual([len(e["tracks"]) for e in entries], [36, 35, 111])
        for entry in entries:
            tracks = entry["tracks"]
            self.assertEqual(len({t["id"] for t in tracks}), len(tracks))
            game = tracks[0]["gd3"][2]
            self.assertEqual(set(entry["extras"]), {game + ext for ext in (".txt", ".m3u", ".png")})
            m3u = "".join(t["filename"] + "\r\n" for t in tracks).encode("ascii")
            self.assertEqual(kit["sha"](m3u), entry["extras"][game + ".m3u"])
            for tr in tracks:
                self.assertNotRegex(tr["filename"], r"BGM #|Jingle #")
                self.assertTrue(all(tr["gd3"]))
                self.assertEqual(tr["gd3"][9], "denjhang")
        third = entries[2]["tracks"]
        for start, count, offset, source in ((42, 31, 900, entries[0]), (73, 34, 950, entries[1])):
            original = {t["id"]: t["gd3"] for t in source["tracks"]}
            for i, track in enumerate(third[start:start + count], 1):
                self.assertEqual(track["id"], offset + i)
                self.assertTrue(track["gd3"][0].startswith(original[i][0] + " ("))
                self.assertTrue(track["gd3"][1].startswith(original[i][1] + "（"))
        self.assertTrue(all("Editorial title" in t["gd3"][10] for t in third[107:]))

    def test_sound_pack_digest_guards_tags_and_attachments(self):
        sets = kit["gba_sounds"]
        self.assertEqual(sorted(e["count"] for e in sets.values()), [
            3, 8, 16, 16, 19, 20, 22, 22, 27, 28, 28, 30, 31, 34, 35, 35,
            36, 37, 37, 38, 39, 40, 40, 43, 47, 58, 58, 58, 62, 67, 77, 86,
            91, 110, 118, 139, 198, 199, 228, 233, 255, 276, 342, 686,
        ])
        files = {"Fixture.png": b"\x89PNG\r\n\x1a\n", "Fixture.txt": b"OK",
                 "Fixture.m3u": b"001 Test.vgz\r\n", "001 Test.vgz": self.blob}
        digest = kit["sound_digest"](sorted(files.items()))
        sets["Fixture"] = dict(count=1, folder="Fixture", sha256=digest)
        self.addCleanup(sets.pop, "Fixture")
        files["001 Test.vgz"] = gzip.compress(self.blob)
        _, result = kit["release_zip"](files)
        self.assertEqual(result, ("Fixture", 1))
        for name in ("Fixture.png", "Fixture.txt", "Fixture.m3u", "001 Test.vgz"):
            bad = dict(files)
            if name.endswith(".vgz"):
                bad[name] = gzip.compress(kit["tag"](self.blob[:65], ["Other", *self.fields[1:]]))
            else:
                bad[name] += b"x"
            with self.assertRaises(ValueError):
                kit["release_zip"](bad)

    def test_release_from_uncompressed_vgm(self):
        cover = b"\x89PNG\r\n\x1a\nfixture"
        files = {"test.png": cover, "test.txt": b"Test", "test.m3u": b"01 Test.vgm\r\n",
                 "01 Test.vgm": self.blob}
        track = dict(filename="01 Test.vgz", sha256=kit["sha"](self.blob), gd3=self.fields)
        extras = {"test.png": kit["sha"](cover), "test.txt": kit["sha"](b"Test"),
                  "test.m3u": kit["sha"](b"01 Test.vgz\r\n")}
        kit["catalog"]["gba-test"] = dict(folder="Test", tracks=[track], extras=extras)
        self.addCleanup(kit["catalog"].pop, "gba-test")
        packed, result = kit["release_zip"](files)
        self.assertEqual(result, ("Test", 1))
        with zipfile.ZipFile(io.BytesIO(packed)) as z:
            self.assertEqual(gzip.decompress(z.read("01 Test.vgz")), self.blob)
            self.assertEqual(z.read("test.m3u"), b"01 Test.vgz\r\n")
            self.assertEqual(z.read("test.png"), cover)
        files["test.txt"] = b"Edited"
        with self.assertRaises(ValueError):
            kit["release_zip"](files)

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
        self.assertEqual(len(sets), 11)
        self.assertEqual(sum(x["count"] for x in sets.values()), 234)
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

    def test_historical_credit_revision_must_be_complete(self):
        original = {"a.txt": b"original", "b.vgz": b"first"}
        corrected = {"a.txt": b"updated", "b.vgz": b"second"}
        sets = kit["historical"]
        sets["fixture"] = dict(
            count=1,
            members={n: kit["sha"](b) for n, b in original.items()},
            credit_revision={n: kit["sha"](b) for n, b in corrected.items()},
        )
        self.addCleanup(sets.pop, "fixture")
        for files in (original, corrected, {**original, "a.txt": b"updated"}):
            with zipfile.ZipFile(io.BytesIO(), "w") as z:
                for n, b in files.items():
                    z.writestr(n, b)
                if files in (original, corrected):
                    self.assertEqual(kit["verify"](z), ("fixture", 1))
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

    def test_optional_cover_is_bound_to_the_pack(self):
        catalog = kit["catalog"]
        self.assertEqual(sorted(len(v["tracks"]) for v in catalog.values()
                                if "cover_sha256" in v), [39, 84])
        track = dict(filename="01 Fixture.vgz", sha256=kit["sha"](self.blob), gd3=self.fields)
        cover = b"\xff\xd8cover\xff\xd9"
        entry = dict(folder="Test", tracks=[track], cover_sha256=kit["sha"](cover))
        catalog["cover-test"] = entry
        self.addCleanup(catalog.pop, "cover-test")
        files = {"test.png": b"\x89PNG\r\n\x1a\n", "test.txt": b"Test",
                 "test.m3u": b"01 Fixture.vgz\n", track["filename"]: gzip.compress(self.blob)}
        for extra in ({}, {"Cover.jpg": cover}):
            packed, result = kit["release_zip"](files | extra)
            self.assertEqual(result, ("Test", 1))
            with zipfile.ZipFile(io.BytesIO(packed)) as z:
                if extra:
                    with self.assertRaisesRegex(ValueError, "Cover.jpg"):
                        kit["verify"](z, forum=True)
                else:
                    self.assertEqual(kit["verify"](z, forum=True), result)
        for extra in ({"Cover.jpg": cover + b"!"}, {"other.jpg": cover},
                      {"Cover.jpg": cover, "extra.txt": b"x"}, {"test.png": b"bad"}):
            with self.assertRaises(ValueError):
                kit["release_zip"](files | extra)
        personal = files | {"Cover.jpg": cover}
        forum, _ = kit["release_zip"](personal, forum=True)
        self.assertEqual(personal["Cover.jpg"], cover)
        with zipfile.ZipFile(io.BytesIO(forum)) as z:
            self.assertEqual({n: z.read(n) for n in z.namelist()}, files)
            self.assertEqual(kit["verify"](z, forum=True), ("Test", 1))
        del entry["cover_sha256"]
        with self.assertRaisesRegex(ValueError, "No catalog entry"):
            kit["release_zip"](personal, forum=True)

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
