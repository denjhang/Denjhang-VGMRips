"""VGM 1.71 Namco C352 instrument log. All sample data are signed mono PCM8."""

import math
import struct

from ymz280 import _wait


class C352Writer:
    def __init__(self, rate):
        if not isinstance(rate, int) or not 44100 <= rate <= 200000:
            raise ValueError("Invalid C352 rate")
        self.rate = rate
        self.clock = rate * 288
        self.rom = bytearray()
        self.starts = {}
        self.events = []
        self.max_pitch_error_cents = 0.0
        self.live = set()

    @property
    def sample_count(self):
        return len(self.starts)

    def _add(self, t, ch, patch, hz, left, right):
        if not 0 <= ch < 32 or not 0 <= t or self.events and t < self.events[-1][0]:
            raise ValueError("Invalid C352 channel or time")
        if hz:
            freq = round(hz * 65536 / self.rate)
            if not 1 <= freq <= 65535 or not 0 <= left <= 1 or not 0 <= right <= 1:
                raise ValueError(f"Invalid C352 pitch or volume {hz}, {left}, {right}")
            cents = abs(1200 * math.log2((freq * self.rate / 65536) / hz))
            self.max_pitch_error_cents = max(self.max_pitch_error_cents, cents)
            volume = (round(left * 255) << 8) | round(right * 255)
        else:
            volume = freq = 0
        self.events.append((t, ch, patch, freq, volume))

    def note_on(self, t, ch, pcm, loop, hz, left, right):
        if not pcm or len(pcm) > 65535 or loop is not None and not 0 <= loop < len(pcm) or hz <= 0:
            raise ValueError("Invalid C352 sample or pitch")
        if pcm not in self.starts:
            # Match on the low 16 bits of the cursor. A one-shot stops on a
            # zero guard byte, a loop plays the last sample before wrapping.
            if (len(self.rom) & 65535) + len(pcm) + 1 > 65536:
                self.rom.extend(bytes(-len(self.rom) % 65536))
            if len(self.rom) + len(pcm) >= 1 << 24:
                raise ValueError("C352 sample bank overflow")
            self.starts[pcm] = len(self.rom)
            self.rom.extend(pcm)
            self.rom.append(0)
        start = self.starts[pcm]
        patch = (start >> 16, start & 65535,
                 (start & 65535) + len(pcm) - int(loop is not None),
                 None if loop is None else (start & 65535) + loop)
        self._add(t, ch, patch, hz, left, right)
        self.live.add(ch)

    def update(self, t, ch, hz, left, right):
        if ch not in self.live or hz <= 0:
            raise ValueError("C352 update without a sounding note")
        self._add(t, ch, None, hz, left, right)

    def note_off(self, t, ch):
        if ch in self.live:
            self.live.remove(ch)
            self._add(t, ch, None, 0, 0, 0)

    def finish(self, total, loop_at=None, gain_db=0):
        if not self.rom or total <= 0 or self.events[-1][0] > total:
            raise ValueError("Invalid C352 duration")
        if loop_at is not None and not 0 <= loop_at < total:
            raise ValueError("Invalid C352 loop")
        b = bytearray(256)
        struct.pack_into("<4sII", b, 0, b"Vgm ", 0, 0x171)
        struct.pack_into("<I", b, 0x18, total)
        struct.pack_into("<I", b, 0x34, 256 - 0x34)
        b[0xD6] = 72
        struct.pack_into("<I", b, 0xDC, self.clock)
        b[0x7C] = round(gain_db * 32 / (20 * math.log10(2))) & 255
        b.extend(b"\x67\x66\x92" + struct.pack("<III", len(self.rom)+8, len(self.rom), 0))
        b.extend(self.rom)
        state, before, regs = {}, {}, {}
        pending = loop_at
        time = 0
        keys = False

        def write(reg, val, force=False):
            if force or regs.get(reg) != val:
                b.extend(struct.pack(">BHH", 0xE1, reg, val))
                regs[reg] = val

        def flush():
            nonlocal keys
            if keys:
                write(0x202, 0, True)
                keys = False

        def event(ch, patch, freq, volume):
            nonlocal keys
            reg = ch * 8
            if not freq:
                state.pop(ch, None)
                write(reg + 3, 0x2000, True)
                keys = True
                return
            write(reg, volume)
            write(reg+2, freq)
            if patch is not None:
                for offset, val in enumerate(patch, 4):
                    if val is not None:
                        write(reg+offset, val)
                write(reg+3, 0x4000 | (2 if patch[3] is not None else 0), True)
                keys = True
            state[ch] = (patch if patch else state[ch][0], freq, volume)

        for t, ch, patch, freq, volume in [*self.events, (total, None, None, 0, 0)]:
            if time != t:
                flush()
            if pending is not None and t >= pending:
                _wait(b, pending-time)
                struct.pack_into("<II", b, 0x1C, len(b)-0x1C, total-pending)
                time, pending = pending, None
                before = state.copy()
                # The next attack on every voice must re-establish its bank,
                # pitch and level even when first-pass values happened to match.
                regs.clear()
            _wait(b, t-time)
            time = t
            if ch is not None:
                event(ch, patch, freq, volume)
        flush()
        if loop_at is not None:
            for ch in sorted(state.keys() - before.keys()):
                event(ch, None, 0, 0)
            for ch, (patch, freq, volume) in before.items():
                same = ch in state and state[ch][0] == patch
                event(ch, None if same else patch, freq, volume)
            flush()
        b.append(0x66)
        struct.pack_into("<I", b, 0x14, len(b) - 0x14)
        b.extend(b"Gd3 " + struct.pack("<II", 0x100, 22) + bytes(22))
        struct.pack_into("<I", b, 4, len(b)-4)
        return bytes(b)
