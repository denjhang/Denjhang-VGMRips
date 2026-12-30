"""YMZ280B VGM writer tests use only short, synthetic byte patterns."""

import runpy
import struct
import unittest
from pathlib import Path


kit = Path(__file__).resolve().parents[1] / "scripts/vgmkit"
YmzWriter = runpy.run_path(str(kit / "ymz280.py"))["YmzWriter"]


def u32(data, pos):
    return struct.unpack_from("<I", data, pos)[0]


def parse(data):
    """Independently walk the stream and record the time at each command."""
    pos = 0x34 + u32(data, 0x34)
    t = 0
    blocks, events, times = {}, [], {}
    while True:
        times[pos] = t
        op = data[pos]
        pos += 1
        if op == 0x66:
            return blocks, events, times, t, pos
        if op == 0x67:
            assert data[pos:pos + 2] == b"\x66\x86"
            size, n, addr = struct.unpack_from("<III", data, pos + 2)
            assert not addr and n + 8 == size & 0x7FFFFFFF
            assert size >> 31 not in blocks
            blocks[size >> 31] = data[pos + 14:pos + 14 + n]
            pos += 14 + n
        elif op in (0x5D, 0xAD, 0xB3):
            events.append((t, op, data[pos], data[pos + 1]))
            pos += 2
        elif op == 0x61:
            t += struct.unpack_from("<H", data, pos)[0]
            pos += 2
        elif op in (0x62, 0x63):
            t += 735 if op == 0x62 else 882
        elif 0x70 <= op <= 0x7F:
            t += op - 0x6F
        else:
            raise AssertionError(f"Unexpected opcode {op:02x}")


class YmzTests(unittest.TestCase):
    def test_pcm16_endianness_mode_update_and_stop(self):
        w = YmzWriter(15768 * 768)
        pcm = struct.pack("<3h", -32768, 0x1234, -1)
        w.note_on(0, 0, pcm, None, 15768, 0.75, 0.75, pcm16=True)
        w.update(1, 0, 47304, 1, 1)
        w.note_off(2, 0)
        blocks, events, _, _, _ = parse(w.finish(3))
        self.assertEqual(blocks[0], struct.pack(">3h", -32768, 0x1234, -1))
        self.assertEqual([v for _, _, r, v in events if r == 1], [0xE0, 0xE1, 0x61])
        self.assertIn((0, 0x5D, 0x63, 6), events)
        for data, loop in [(pcm[:-1], None), (pcm, 1)]:
            with self.assertRaisesRegex(ValueError, "Unaligned"):
                w.note_on(3, 0, data, loop, 15768, 1, 1, pcm16=True)

    def test_pcm_loop_and_retrigger(self):
        w = YmzWriter()
        pcm = bytes([128, 255, 0, 127])
        w.note_on(0, 0, pcm, 1, 44100, 1, 1)
        w.update(1, 0, 44100, 1, 1)
        w.update(2, 0, 88200, 0, 0.5)
        w.note_on(3, 0, pcm, None, 44100, 1, 0)
        w.note_off(4, 0)
        w.update(5, 0, 44100, 1, 1)
        data = w.finish(6)
        blocks, events, _, t, _ = parse(data)
        self.assertEqual(t, 6)
        self.assertEqual(blocks, {0: pcm})
        self.assertEqual(u32(data, 0x68), 16934400)
        self.assertEqual(u32(data, 0x80), 0)
        self.assertEqual(events[0], (0, 0x5D, 255, 128))
        self.assertEqual({x[0] for x in events}, {0, 2, 3, 4})
        regs = {r: v for t, _, r, v in events if not t}
        self.assertEqual([regs[0x60+i] for i in range(4)], [0, 1, 4, 4])
        self.assertEqual([regs[i] for i in range(4)], [255, 0xD0, 255, 8])
        self.assertEqual([v for _, _, r, v in events if r == 1],
                         [0xD0, 0xD1, 0x51, 0xC0, 0x40])
        self.assertIn((2, 0x5D, 2, 128), events)
        self.assertIn((2, 0x5D, 3, 15), events)
        self.assertIn((3, 0x5D, 3, 1), events)

    def test_dual_roms_and_register_banks(self):
        w = YmzWriter()
        a, b = bytes(0x10345), b"abc"
        for ch, pcm in ((7, a), (7, b), (8, b), (15, b)):
            w.note_on(0, ch, pcm, 0, 22050, 1, 1)
        data = w.finish(735)
        self.assertEqual((w.chip_count, w.sample_count, w.rom_bytes), (2, 3, len(a)+6))
        self.assertEqual(u32(data, 0x68), 16934400 | 0x40000000)
        blocks, events, _, t, _ = parse(data)
        self.assertEqual(t, 735)
        self.assertEqual(blocks, {0: a + b, 1: b})
        regs = {(op, r): v for _, op, r, v in events}
        self.assertEqual([regs[0x5D, 0x3C+i] for i in (0, 32, 64)], [1, 3, 0x45])
        self.assertEqual([regs[0xAD, 0x3C+i] for i in (0, 32, 64)], [0, 0, 0])
        self.assertEqual([regs[0xAD, r] for r in (0, 1, 28, 29)], [127, 0xD0]*2)

    def test_timing_tags_and_dmg_triggers(self):
        w = YmzWriter()
        for _ in range(2):
            w.dmg(882, 4, 128)
        for at in (0, 1, 882, 90000, 149999):
            data = w.finish(150000, at, "試聴", "G", artist="A", date="2004", notes="N")
            blocks, events, times, t, gd3 = parse(data)
            self.assertEqual(blocks, {})
            self.assertEqual(events, [(882, 0xB3, 4, 128)] * 2)
            self.assertEqual(u32(data, 0x80), 4194304)
            self.assertEqual(u32(data, 0x68), 0)
            self.assertEqual(t, 150000)
            self.assertEqual(u32(data, 0x18), t)
            self.assertEqual(u32(data, 0x20), t - at)
            self.assertEqual(times[0x1C + u32(data, 0x1C)], at)
            self.assertEqual(u32(data, 4), len(data) - 4)
            self.assertEqual(gd3, 0x14 + u32(data, 0x14))
            self.assertEqual(data[gd3:gd3+4], b"Gd3 ")
            self.assertEqual(u32(data, gd3+8), len(data) - gd3 - 12)
            self.assertEqual(data[gd3+12:].decode("utf-16le").split("\0"),
                             ["試聴", "", "G", "", "Game Boy Advance", "", "A",
                              "", "2004", "", "N", ""])

    def test_loop_register_state(self):
        w = YmzWriter()
        w.note_on(0, 0, b"abc", 0, 44100, 1, 1)
        w.update(120, 0, 22050, 0.5, 0.5)
        w.note_on(140, 8, b"def", 1, 44100, 1, 1)
        _, events, _, _, _ = parse(w.finish(200, 100))
        tail = [(op, r, v) for t, op, r, v in events if t == 200]
        self.assertIn((0x5D, 0, 255), tail)
        self.assertIn((0x5D, 2, 255), tail)
        self.assertFalse(any(op == 0x5D and r == 1 for op, r, _ in tail))
        self.assertIn((0xAD, 1, 0x50), tail)

    def test_relative_psg_mix_and_global_gain(self):
        w = YmzWriter()
        w.note_on(0, 0, b"abc", 0, 44100, 1, 1)
        self.assertEqual(u32(w.finish(1, dmg_volume=64), 0xBC), 0)
        w.dmg(0, 0x16, 0x80)
        self.assertEqual(u32(w.finish(1), 0xBC), 0)
        data = w.finish(100, 40, dmg_volume=0x40, gain_db=6)
        extra = 0xBC + u32(data, 0xBC)
        self.assertEqual(struct.unpack_from("<III", data, extra), (12, 0, 4))
        volume = extra + 8 + u32(data, extra + 8)
        self.assertEqual(struct.unpack_from("<BBBH", data, volume), (1, 0x13, 0, 0x8040))
        blocks, _, times, t, _ = parse(data)
        self.assertEqual(blocks, {0: b"abc"})
        self.assertEqual(t, 100)
        self.assertEqual(times[0x1C + u32(data, 0x1C)], 40)
        self.assertEqual(data[0x7C], 32)
        self.assertEqual(w.finish(1, gain_db=-6)[0x7C], 0xE0)
        self.assertEqual(w.finish(1, gain_db=-12)[0x7C], 0xC1)
        self.assertEqual(w.finish(1, gain_db=36.12)[0x7C], 0xC0)
        with self.assertRaises(ValueError):
            w.finish(1, dmg_volume=0x8000)
        with self.assertRaises(ValueError):
            w.finish(1, gain_db=-20)

    def test_limits(self):
        w = YmzWriter()
        for ch, pcm, loop, hz in ((16, b"a", 0, 1), (-1, b"a", 0, 1),
                                  (0, b"", None, 1), (0, b"ab", 2, 1),
                                  (0, b"ab", -1, 1), (0, b"ab", 1, 0)):
            with self.assertRaises(ValueError):
                w.note_on(0, ch, pcm, loop, hz, 1, 1)
        w.note_on(10, 5, b"abc", 2, 100000, 1, 1)
        self.assertEqual(w.clipped_rates, 1)
        self.assertGreater(w.max_pitch_error_cents, 0)
        with self.assertRaises(ValueError):
            w.note_off(9, 5)
        with self.assertRaises(ValueError):
            w.finish(9)
        with self.assertRaises(ValueError):
            w.finish(10, 10)
