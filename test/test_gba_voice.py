"""Synthetic directory and delta-code fixtures for the B3CJ streaming voices."""

import importlib.util
import struct
import unittest
from pathlib import Path


path = Path(__file__).resolve().parents[1] / "scripts/vgmkit/gba_voice.py"
spec = importlib.util.spec_from_file_location("gba_voice", path)
voice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice)


def archive(idx=1, samples=4):
    count = idx + 1
    block = (8 + 8 * count + 15) // 16
    root = bytearray(16 * block)
    struct.pack_into("<HHI", root, 0, count, 1, 4)
    for n in range(count):
        struct.pack_into("<II", root, 8 + n * 8, block, int(n == idx))
    return root + struct.pack("<I", samples) + b"\x17\x78" + bytes(10)


class VoiceTest(unittest.TestCase):
    def test_high_first_adaptive_delta(self):
        # A 127-unit initial step. Only the output is clipped.
        self.assertEqual(voice._decode(b"\x17\x78", 4), struct.pack("<4h", 47, 285, 853, 763))
        self.assertEqual(voice._decode(b"\x8f\x01", 3), struct.pack("<3h", -15, -253, -216))
        with self.assertRaises(ValueError):
            voice._decode(b"\x00", 3)

    def test_empty_directory_slots_and_padding(self):
        [(key, payload, n)] = voice._entries(archive(7, 3))
        self.assertEqual((key, n), (2007, 3))
        self.assertEqual(voice._decode(payload, n), struct.pack("<3h", 47, 285, 853))

    def test_known_odd_tail_is_bounded(self):
        [(key, payload, n)] = voice._entries(archive(21, 25))
        self.assertEqual((key, n), (2021, 24))
        self.assertEqual(len(voice._decode(payload, n)), 48)
        with self.assertRaisesRegex(ValueError, "sample count"):
            list(voice._entries(archive(22, 25)))

    def test_reject_invalid_extent_and_checksum(self):
        data = archive()
        with self.assertRaisesRegex(ValueError, "extent"):
            list(voice._entries(data[:-1]))
        struct.pack_into("<I", data, 16, 0)
        with self.assertRaisesRegex(ValueError, "extent"):
            list(voice._entries(data))
        with self.assertRaisesRegex(ValueError, "archive"):
            voice.decode_voices(data)


if __name__ == "__main__":
    unittest.main()
