"""FFTA playlist, VBlank and silent-tail checks on synthetic data."""

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

KIT = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
sys.path.insert(0, str(KIT))
import gba_ffta as ff


class FftaTest(unittest.TestCase):
    def test_regions_and_song_ids(self):
        self.assertEqual(len(ff.TITLES), 47)
        self.assertEqual(len(set(n for n, _ in ff.TITLES)), 47)
        self.assertEqual([n for n, _ in ff.TITLES[-5:]], [48, 49, 13, 43, 44])
        self.assertEqual(ff.DRIVERS["AFXE"].width, 1)
        self.assertEqual(ff.DRIVERS["AFXJ"].width, 2)
        self.assertTrue(all(t for n, t in ff.TITLES))

    def test_start_vblank(self):
        with patch.object(ff.Player, "__init__", return_value=None):
            player = ff.FftaPlayer.__new__(ff.FftaPlayer)
            player.cpu = Mock()
            player.__init__(ff.DRIVERS["AFXE"], b"", 42)
            player.cpu.mem_write.assert_called_once_with(0x04000006, b"\xa0\x00")

    def test_one_shot_tail(self):
        data = dict(positions=[7] * 500, pcm=[(187, 0, 0, 0, 0, 0)], psg=[])
        tags = {"fade": "1", "length": "0:03"}
        self.assertEqual(ff.limits(data, tags), (None, 195))
        data["psg"].append((200, 0x04000062, 1, 0))
        self.assertEqual(ff.limits(data, tags), (None, 208))
        data["positions"] = data["positions"][:204]
        self.assertEqual(ff.limits(data, tags), (None, 204))

    def test_single_pass_tag(self):
        with patch.object(ff, "trace") as trace:
            ff.capture(b"", "AFXE", 17, {"length": "2:17"})
            self.assertEqual(trace.call_args.args[3], 280)
            self.assertIs(trace.call_args.kwargs["player_type"], ff.FftaPlayer)


if __name__ == "__main__":
    unittest.main()
