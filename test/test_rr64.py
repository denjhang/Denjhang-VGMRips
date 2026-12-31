"""Check the SCSP page schedule without a USF library or audio device."""
import importlib.util
from pathlib import Path
import struct
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("numpy"), "requires numpy")
class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/vgmkit"))
        try:
            import rr64_scsp
            cls.rr = rr64_scsp
        finally:
            sys.path.pop(0)

    def test_boundaries_all_phases(self):
        rr = self.rr
        # 7349 native frames are exactly one third of a second. Check
        # every possible starting phase over a full second of both clocks.
        for pos in range(rr.RATE):
            end = rr.page_end(pos, pos+rr.PAGE+1)
            self.assertLessEqual(end-pos, rr.PAGE)
            self.assertGreater(end-pos, rr.PAGE//2)
            ticks = end*44100//rr.RATE
            self.assertEqual((ticks*rr.RATE+44099)//44100, end)
            for hz in rr.OUTPUT_RATES:
                sample = (ticks*hz+44099)//44100
                phase = (sample-1)*rr.RATE*2048//hz
                self.assertEqual((phase+2047)//2048, end, (pos, hz))

    def test_spans_do_not_split_a_restart(self):
        rr = self.rr
        bank = rr.np.zeros((800, 2), dtype=rr.np.int16)
        spans = [(0, 700), (120, 580), (700, 100)]
        raw = rr.encode(bank, spans, dict(title="Test", game="Test", year="", artist=""))
        pos, tick = 256, 0
        writes, triggered = [], []
        while raw[pos] != 0x66:
            op = raw[pos]
            if op == 0x67:
                pos += 7 + int.from_bytes(raw[pos+3:pos+7], "little")
            elif op == 0x68:
                self.assertEqual(raw[pos+1:pos+3], b"\x66\x06")
                writes.append(int.from_bytes(raw[pos+9:pos+12], "little"))
                pos += 12
            elif op == 0xc5:
                addr, data = struct.unpack_from(">HB", raw, pos+1)
                if addr == 8*32 and data == 0x18:
                    triggered.append((tick, writes))
                    writes = []
                pos += 4
            elif op == 0x61:
                tick += int.from_bytes(raw[pos+1:pos+3], "little")
                pos += 3
            else:
                self.fail(f"Unexpected command {op:02x}")
        self.assertEqual([t for t, _ in triggered], [0, 1024, 2048])
        self.assertEqual(triggered[1][1], [188]*3 + [324]*3)
        self.assertEqual(triggered[-1][1], [256]*3 + [100]*3 + [2]*3)
        self.assertEqual(tick, int.from_bytes(raw[24:28], "little"))
        self.assertEqual(tick*rr.RATE//44100, 1380)
