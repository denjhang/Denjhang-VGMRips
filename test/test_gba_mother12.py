import json
from pathlib import Path
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts" / "vgmkit"
sys.path.insert(0, str(SCRIPTS))
import gba_gsf_sets as sets
import gba_mother12 as mother
from gba_sappy import ticks
from gba_slides import interpolate


class Mother12Test(unittest.TestCase):
    def test_track_index(self):
        names = json.loads((SCRIPTS / mother.GAME.titles).read_text("utf8"))
        self.assertEqual([len(names[bank.key]) for bank in mother.GAME.banks], [48, 151])
        # Song 1 is a distinct cue in each bank. The second set also
        # contains song IDs that would wrap with the one-byte patch.
        self.assertEqual(names["A2UJ1"][0][0], names["A2UJ2"][0][0])
        self.assertNotEqual(names["A2UJ1"][0][1], names["A2UJ2"][0][1])
        self.assertEqual(names["A2UJ2"][-1][0], 322)

    def test_separate_drivers(self):
        one, two = [bank.driver for bank in mother.GAME.banks]
        self.assertEqual(one.patch, two.patch)
        self.assertEqual((one.width, two.width), (1, 2))
        self.assertFalse(one.mono)
        self.assertTrue(two.mono)

    def test_missing_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / mother.GAME.banks[0].filename).touch()
            with self.assertRaisesRegex(ValueError, "supported GSF set"):
                mother.build(folder, folder, None, 1)

    def test_credits_keep_original_tag(self):
        fields = {"artist": "Keiichi Suzuki, Hirokazu Tanaka, Akio Ohmori, Ritsuo Kamimura"}
        task = sets.Track(None, mother.GAME.banks[1], "201", 1, fields, "ギーグの逆襲！")
        en, ja, note = mother.credits(task)
        self.assertEqual(en, "Keiichi Suzuki, Hirokazu Tanaka")
        self.assertEqual(ja, "鈴木慶一、田中宏和")
        self.assertIn("Mother 2 ID 1", note)
        self.assertIn(fields["artist"], note)

    def test_short_alert(self):
        track = sets.Track(None, mother.GAME.banks[0], "115", 43, {}, "警報")
        data = dict(positions=list(range(1, 112)) * 4)
        self.assertEqual(mother.measure(data, track), (1, 112))
        data["positions"][346] = 0
        with self.assertRaises(ValueError):
            mother.measure(data, track)

    def test_wide_pitch_bend(self):
        # One low key-on followed by a pitch update and a key-off.
        # The second voice must not truncate the first voice's pitch.
        rate = 8192
        clock = 8_467_200
        step = 503 << 10
        events = [(0, 0, sets.ROM, step, 50, 60), (1, 1, sets.ROM, 32768 << 10, 10, 10),
                  (2, 0, -1, 30000 << 10, 25, 30), (3, 0, 0, 0, 0, 0)]
        data, cents = interpolate(dict(pcm=events, rate=rate), 4, clock)
        refined = [e for e in data["pcm"] if e[1] == 0]
        self.assertEqual([e[2] for e in refined if e[2] >= 0], [sets.ROM, 0])
        self.assertEqual(refined[-2:], events[-2:])
        self.assertLess(cents, 0.2)
        # Compare the integrated sample cursor to the requested pitch
        # at every register write, including any fractional VBlank times.
        position = 0
        for left, right in zip(refined[:-2], refined[1:]):
            position += (ticks(right[0]) - ticks(left[0])) * left[3] * rate / (1 << 23) / 44100
            self.assertLess(abs(position - ticks(right[0]) * 503 / 44100), 0.02)


if __name__ == "__main__":
    unittest.main()
