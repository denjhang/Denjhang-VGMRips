"""Synthetic fixtures. No game or music data is required for the unit tests."""

import gzip
import struct
import sys
import tempfile
import unittest
import wave
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/vgmkit"))
import gba
import gba_sappy as sappy
import gba_se


def gsf(address, data, tags):
    raw = struct.pack("<III", sappy.ROM, address, len(data)) + data
    packed = zlib.compress(raw)
    return (struct.pack("<4sIII", b"PSF\x22", 0, len(packed), zlib.crc32(packed))
            + packed + b"[TAG]" + tags)


class GbaTest(unittest.TestCase):
    def test_effect_waits_and_silent_release(self):
        data = dict(positions=[1, 1, 0], psg=[(0, 0, 0, 0)], pcm=[
            (0, 0, sappy.ROM, 1, 90, 90),
            (3, 0, -1, 1, 0, 0),
            (50, 0, 0, 0, 0, 0),
        ])
        self.assertEqual(next(gba_se.parts("B3CJ", 100, data))[1], (None, 6))
        data["positions"][-1] = 1
        with self.assertRaisesRegex(ValueError, "did not finish"):
            list(gba_se.parts("B3CJ", 100, data))

    def test_voice_uses_one_original_sample(self):
        for number, pcm, stored in [(400, b"\x80\x7F", b"\x80\x7F"),
                                    (2001, b"\x34\x12", b"\x12\x34")]:
            clip = gba_se.voice_clip(number, "Test", "", pcm)
            self.assertEqual(clip.raw[0x10F:0x111], stored)
            self.assertEqual(struct.unpack_from("<I", clip.raw, 0x68)[0], 15768 * 768)
            self.assertEqual(clip.report["samples"], 1 if number == 2001 else 2)

    def test_gsf_patch_and_crc(self):
        d = sappy.Driver("test", sappy.ROM + 42, 2, False)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.minigsf"
            raw = gsf(d.patch, b"\x01\x02", b"_lib=demo.gsflib\nlength=1:02.3\n")
            path.write_bytes(raw)
            song, tags = sappy.read_song(path, d, "demo.gsflib")
            self.assertEqual(song, 513)
            self.assertAlmostEqual(sappy.duration(tags), 62.3)
            with self.assertRaises(ValueError):
                sappy.read_song(path, d, "other.gsflib")
            path.write_bytes(raw[:16] + b"\0" + raw[17:])
            with self.assertRaisesRegex(ValueError, "CRC"):
                sappy.read_gsf(path)

    def test_song_loop_and_one_shot(self):
        cycle = list(range(10, 410))
        data = dict(positions=[1, 2] + cycle * 2, pcm=[], channels=1)
        self.assertEqual(gba.loop_frames(data), (3, 403))
        data["positions"][-1] = 0
        self.assertEqual(gba.loop_frames(data), (None, 802))
        data["positions"] = [30] * 500
        self.assertEqual(gba.loop_frames(data), (None, 500))

    def test_fast_tempo_needs_matching_triggers(self):
        cycle = list(range(10, 410))
        second = [s if s % 2 else s + 1000 for s in cycle]
        starts = [(i, 0, sappy.ROM, 1 << 23, 60, 60) for i in range(0, 800, 8)]
        data = dict(positions=cycle + second, pcm=starts, psg=[], channels=1)
        self.assertEqual(gba.loop_frames(data), (2, 402))
        data["pcm"] = starts[:50]
        self.assertEqual(gba.loop_frames(data), (None, 800))

    def test_natural_stop_preserves_last_block(self):
        rom = struct.pack("<HHIII", 0, 0, 16000 * 1024, 0, 320) + bytes(320)
        start = (0, 0, sappy.ROM, 1 << 23, 20, 20)
        stop = (1, 0, 0, 0, 0, 0)
        data = dict(rate=sappy.FPS * 264, pcm=[start, stop])
        events = gba._pcm_events(rom, data, 3, {})
        self.assertEqual(events[1][0], 2)
        data["rate"] = sappy.FPS * 100
        self.assertEqual(gba._pcm_events(rom, data, 3, {})[1][0], 1)

    def test_instrument_conversion(self):
        pcm = bytes([0x80, 0xFF, 0, 0x7F])
        rom = struct.pack("<HHIII", 0, 0x4000, 16000 * 1024, 1, 4) + pcm
        addr = sappy.ROM
        self.assertEqual(sappy.wave(rom, addr), (pcm, 1, 16000))
        with self.assertRaises(ValueError):
            sappy.wave(rom[:-1], addr)
        data = dict(positions=[1, 2, 3, 0], rate=16000, channels=2, peak=2,
                    reverb=0, psg=[], pcm=[
                        (0, 0, addr, 1 << 23, 70, 90),
                        (1, 0, -1, 1 << 22, 20, 40),
                        (1, 1, addr, 1 << 23, 50, 60),
                        (2, 0, 0, 0, 0, 0),
                        (3, 1, 0, 0, 0, 0),
                    ])
        result, report = gba.encode(rom, data, {"game": "Demo"})
        vgm = gzip.decompress(result)
        self.assertEqual(vgm[0x100:0x103], b"\x67\x66\x86")
        self.assertEqual(vgm[0x10F:0x113], pcm)
        self.assertEqual(report["samples"], 1)
        self.assertEqual(report["pcm_key_ons"], 2)
        self.assertEqual(report["rom_bytes"], 4)
        self.assertEqual(report["ticks"], sappy.ticks(4))
        with tempfile.TemporaryDirectory() as temp:
            gba.write_bank(rom, Path(temp), [report])
            path = Path(temp) / "08000000.wav"
            self.assertEqual(struct.unpack_from("<2I", path.read_bytes(), -16), (1, 3))
            with wave.open(str(path)) as wav:
                self.assertEqual(wav.getframerate(), 16000)
                self.assertEqual(wav.readframes(4), bytes([0, 127, 128, 255]))

    def test_timing_and_clock(self):
        self.assertEqual(sappy.ticks(262144), 44100 * 4389)
        self.assertGreaterEqual(gba._clock(gba.Counter({75000: 2})), 75000 * 192)

    def test_twelve_pcm_voices_on_two_chips(self):
        rom = struct.pack("<HHIII", 0, 0x4000, 15768 * 1024, 0, 4) + bytes([0, 1, 0, 255])
        data = dict(positions=[1, 0], rate=15768, channels=12, peak=12, reverb=0, psg=[],
                    pcm=[(0, ch, sappy.ROM, 1 << 23, 30, 30) for ch in range(12)])
        packed, report = gba.encode(rom, data, {"game": "Test"})
        raw = gzip.decompress(packed)
        self.assertEqual((report["pcm_key_ons"], report["ymz_chips"]), (12, 2))
        self.assertTrue(struct.unpack_from("<I", raw, 0x68)[0] & 0x40000000)
        for ch in range(12):
            # Key-on, looping PCM8, on either the primary or secondary chip.
            self.assertIn(bytes([0x5D if ch < 8 else 0xAD, 4 * (ch % 8) + 1, 0xD0]), raw)


if __name__ == "__main__":
    unittest.main()
