"""Encode GBA instrument events as YMZ280B PCM voices in a VGM 1.71 log.

Times are absolute 44,100 Hz ticks. A note owns a hardware voice until
note_off or the next note_on on that channel. Each physical chip has its
own sample ROM. PCM data is signed, mono, and already at the source rate.
"""

import math
import struct


def stretch(pcm, loop, factor):
    """Oversample low-register instruments to reduce nine-bit pitch rounding."""
    if factor == 1:
        return pcm, loop
    out = bytearray(len(pcm) * factor)
    signed = memoryview(pcm).cast("b")
    for i, a in enumerate(signed):
        b = signed[i+1] if i+1 < len(pcm) else (signed[loop] if loop is not None else 0)
        for j in range(factor):
            out[i*factor+j] = (a + ((b-a)*j + factor//2)//factor) & 255
    return bytes(out), loop * factor if loop is not None else None


def _wait(out, ticks):
    while ticks:
        n = min(ticks, 65535)
        if n <= 16:
            out.append(0x6F + n)
        elif n in (735, 882):
            out.append(0x62 if n == 735 else 0x63)
        else:
            out.extend(struct.pack("<BH", 0x61, n))
        ticks -= n


class YmzWriter:
    def __init__(self, clock=16_934_400):
        if not isinstance(clock, int) or not 0 < clock < 1 << 30:
            raise ValueError("Invalid YMZ280B clock")
        self.clock = clock
        self._rom = [bytearray(), bytearray()]
        self._starts = [{}, {}]
        self._regs = [{}, {}]
        self._events = []
        self._tick = 0
        self._dmg = False
        self.clipped_rates = 0
        self.max_pitch_error_cents = 0.0

    @property
    def chip_count(self):
        return 2 if self._rom[1] else int(bool(self._rom[0]))

    @property
    def rom_bytes(self):
        return sum(map(len, self._rom))

    @property
    def sample_count(self):
        return sum(map(len, self._starts))

    def _advance(self, t, ch=0):
        if not isinstance(t, int) or t < self._tick:
            raise ValueError("Expected nondecreasing VGM sample times")
        if not isinstance(ch, int) or not 0 <= ch < 16:
            raise ValueError("YMZ280B channel must be 0..15")
        self._tick = t

    def _write(self, ch, reg, value):
        chip, voice = divmod(ch, 8)
        reg += 4 * voice
        if self._regs[chip].get(reg) != value:
            self._regs[chip][reg] = value
            self._events.append((self._tick, chip, reg, value))

    def _params(self, hz, left, right):
        if not (math.isfinite(hz) and hz > 0 and 0 <= left <= 1 and 0 <= right <= 1):
            raise ValueError("Expected positive PCM rate and stereo levels in 0..1")
        # PCM8 uses all nine FNUM bits. ADPCM would have only eight.
        step = self.clock / (384 * 256)
        units = max(1, min(512, round(hz / step)))
        self.clipped_rates += int(hz < step or hz > 512 * step)
        cents = 1200 * abs(math.log2(units * step / hz))
        self.max_pitch_error_cents = max(self.max_pitch_error_cents, cents)
        # See libvgm emu/cores/ymz280b.c update_volumes. The louder side
        # retains the total level, the other has seven attenuation steps.
        level = max(left, right)
        pan = 8 if level == 0 else 8 + round(7 * (right - left) / level)
        return units - 1, round(level * 255), pan

    def _voice(self, ch, mode, fnum, level, pan):
        self._write(ch, 0, fnum & 255)
        self._write(ch, 2, level)
        self._write(ch, 3, pan)
        self._write(ch, 1, mode | (fnum >> 8))

    def note_on(self, t, ch, pcm, loop, hz, left, right, *, pcm16=False, offset=0, end=None):
        """Play a range of a shared instrument. All offsets are in bytes."""
        self._advance(t, ch)
        if end is None:
            end = len(pcm)
        if not isinstance(offset, int) or not isinstance(end, int) or not 0 <= offset < end <= len(pcm):
            raise ValueError("Invalid PCM sample range")
        if not pcm or (loop is not None and (
            not isinstance(loop, int) or not 0 <= loop < end
        )):
            raise ValueError("Empty sample or invalid PCM loop")
        params = self._params(hz, left, right)
        pcm = bytes(pcm)
        if pcm16:
            if len(pcm) % 2 or (loop or 0) % 2 or offset % 2 or end % 2:
                raise ValueError("Unaligned PCM16 data or loop")
            # The chip reads the most significant byte first.
            swapped = bytearray(len(pcm))
            swapped[::2], swapped[1::2] = pcm[1::2], pcm[::2]
            pcm = bytes(swapped)
        chip = ch // 8
        rom, starts = self._rom[chip], self._starts[chip]
        if pcm not in starts:
            # The exclusive stop address must also fit in 24 bits.
            if len(rom) + len(pcm) >= 1 << 24:
                raise ValueError("YMZ280B ROM exceeds 24-bit address space")
            starts[pcm] = len(rom)
            rom.extend(pcm)
        start = starts[pcm]
        stop = start + end
        self.note_off(t, ch)
        for i, addr in enumerate((start + offset, start + (loop or 0), stop, stop)):
            if loop is None and i in (1, 2):
                continue
            for reg, shift in ((0x20, 16), (0x40, 8), (0x60, 0)):
                self._write(ch, reg + i, (addr >> shift) & 255)
        mode = (0xE0 if pcm16 else 0xC0) | (0x10 if loop is not None else 0)
        self._voice(ch, mode, *params)

    def update(self, t, ch, hz, left, right):
        """Change pitch or volume without restarting the sample."""
        self._advance(t, ch)
        control = self._regs[ch // 8].get(4 * (ch % 8) + 1, 0)
        if control & 0x80:
            self._voice(ch, control & 0xF0, *self._params(hz, left, right))

    def note_off(self, t, ch):
        self._advance(t, ch)
        control = self._regs[ch // 8].get(4 * (ch % 8) + 1, 0)
        if control & 0x80:
            self._write(ch, 1, control & 0x7F)

    def dmg(self, t, reg, value):
        """Write a Game Boy PSG register, relative to FF10. Preserve triggers."""
        self._advance(t)
        if not 0 <= reg <= 0x2F or not 0 <= value <= 255:
            raise ValueError("Invalid DMG register write")
        self._dmg = True
        self._events.append((t, 2, reg, value))

    def _restore(self, out, before):
        # A register elided during the first pass must still have that value
        # after the VGM jump. Keep matching sustained instruments running.
        for chip in range(self.chip_count):
            op = 0xAD if chip else 0x5D
            end = self._regs[chip]
            for voice in range(8):
                base = 4 * voice
                key = base + 1
                target = before[chip].get(key, 0)
                current = end.get(key, 0)
                changed = [
                    (reg, v) for reg, v in before[chip].items()
                    if reg & 0x1C == base and reg != key and end[reg] != v
                ]
                new_sample = any(r >= 0x20 for r, _ in changed)
                if current & 0x80 and (not target & 0x80 or new_sample):
                    current &= 0x7F
                    out.extend((op, key, current))
                for reg, val in changed:
                    out.extend((op, reg, val))
                if target != current and key in before[chip]:
                    out.extend((op, key, target))

    def finish(self, total, loop_at=None, title="", game="", *, artist="", date="",
               notes="", dmg_volume=None, gain_db=0):
        """Build a tagged VGM, with the jump before events at loop_at.

        dmg_volume is relative to the player's DMG balance (0x100 = unity).
        gain_db is the global playback gain before the player's volume control.
        """
        if not isinstance(total, int) or not self._tick <= total <= 0xFFFFFFFF:
            raise ValueError("Invalid VGM end time")
        if loop_at is not None and (not isinstance(loop_at, int) or not 0 <= loop_at < total):
            raise ValueError("Invalid VGM loop time")
        fields = [title, "", game, "", "Game Boy Advance", "", artist, "", date, "", notes]
        if any("\0" in field for field in fields):
            raise ValueError("Embedded NUL in GD3 field")
        out = bytearray(0x100)
        struct.pack_into("<4sII", out, 0, b"Vgm ", 0, 0x171)
        struct.pack_into("<I", out, 0x18, total)
        # 1/32 of a doubling per step. 0xC0 is +192, 0xC1 is special (-64).
        gain = round(32 * gain_db / (20 * math.log10(2)))
        if not -64 <= gain <= 192:
            raise ValueError("VGM gain is outside the range -12.04 to +36.12 dB")
        out[0x7C] = max(gain, -63) & 255
        if self._dmg:
            struct.pack_into("<I", out, 0x80, 4_194_304)
            if dmg_volume is not None:
                if not isinstance(dmg_volume, int) or not 0 <= dmg_volume <= 0x7FFF:
                    raise ValueError("Invalid relative DMG volume")
                # VGM 1.70 extra header. All offsets are relative to their fields.
                struct.pack_into("<I", out, 0xBC, len(out) - 0xBC)
                out.extend(struct.pack("<III", 12, 0, 4))
                out.extend(struct.pack("<BBBH3x", 1, 0x13, 0, 0x8000 | dmg_volume))
        struct.pack_into("<I", out, 0x34, len(out) - 0x34)
        if self.chip_count:
            clock = self.clock | (0x40000000 if self.chip_count == 2 else 0)
            struct.pack_into("<I", out, 0x68, clock)
        for chip, rom in enumerate(self._rom):
            if rom:
                size = (len(rom) + 8) | (chip << 31)
                out.extend(b"\x67\x66\x86" + struct.pack("<III", size, len(rom), 0))
                out.extend(rom)
        for chip in range(self.chip_count):
            out.extend((0xAD if chip else 0x5D, 0xFF, 0x80))

        before = [{}, {}]
        now = 0
        pending = loop_at

        def advance(t):
            nonlocal now, pending
            if pending is not None and pending <= t:
                _wait(out, pending - now)
                struct.pack_into("<II", out, 0x1C, len(out) - 0x1C, total - pending)
                now, pending = pending, None
            _wait(out, t - now)
            now = t

        for t, chip, reg, val in self._events:
            advance(t)
            if pending is not None and chip < 2:
                before[chip][reg] = val
            out.extend(((0x5D, 0xAD, 0xB3)[chip], reg, val))
        advance(total)
        if loop_at is not None:
            self._restore(out, before)
        out.append(0x66)
        struct.pack_into("<I", out, 0x14, len(out) - 0x14)
        gd3 = ("\0".join(fields) + "\0").encode("utf-16le")
        out.extend(b"Gd3 " + struct.pack("<II", 0x100, len(gd3)) + gd3)
        struct.pack_into("<I", out, 4, len(out) - 4)
        return bytes(out)
