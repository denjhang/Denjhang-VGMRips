"""Check sound-producing mode bits independently of the metadata catalog."""

import runpy
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "scripts" / "vgmkit"
cho = runpy.run_path(str(KIT / "cho.py"))


class ChoModeTests(unittest.TestCase):
    def test_mode_precedes_music_and_timer_is_off(self):
        # A silent test changes ports, then sets an FM3 operator frequency.
        frames = [bytes.fromhex("fd00 b400 ff00"), bytes.fromhex("fc00 ac01 a800 ff00")]
        raw = cho["encode"](0, 302, 1, 1, frames)
        self.assertEqual(raw[64:70], bytes.fromhex("522b00 522740"))
        loop = 28 + struct.unpack_from("<I", raw, 28)[0]
        self.assertEqual(raw[loop:loop+6], bytes.fromhex("52ac01 52a800"))
        self.assertEqual(struct.unpack_from("<I", raw, 32)[0],
                         cho["samples"](2, 302) - cho["samples"](1, 302))
        self.assertEqual(20 + struct.unpack_from("<I", raw, 20)[0], len(raw))

    def test_r37_both_modes(self):
        rom = ROOT / "local/roms/Mega Drive/ChoRenSha_MD_R37.bin"
        if not rom.exists():
            self.skipTest("Requires local R37 cartridge")
        kit = runpy.run_path(str(KIT / "__main__.py"))
        image = kit["read_input"]("cho", rom)
        driver = image[0x4839E:0x488D4]
        self.assertIn(bytes.fromhex("3e27 0e55 cd0805"), driver)
        self.assertIn(bytes.fromhex("3e27 320040 3e55 320140"), driver)
        for mode in ("original", "arranged"):
            tracks = kit["catalog"]["cho-" + mode]["tracks"]
            generated = dict(cho["dump"](image, mode == "arranged"))
            self.assertEqual(set(generated), set(range(12)))
            for tr in tracks:
                b = generated[tr["id"]]
                self.assertEqual(b[67:70], bytes.fromhex("522740"))
                self.assertEqual(bool(struct.unpack_from("<I", b, 28)[0]), tr["id"] != 11)
                kit["write_track"](b, tr)
