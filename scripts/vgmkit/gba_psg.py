"""Translate the four GBA PSG channels to VGM Game Boy DMG writes."""

# Offsets from REG_BASE, in DMG FF10..FF26 order. GBA inserts alignment
# gaps between the frequency and envelope registers of channels 2 and 4.
_REG = {
    gba: dmg
    for dmg, gba in enumerate((
        0x60, 0x62, 0x63, 0x64, 0x65,
        None, 0x68, 0x69, 0x6C, 0x6D,
        0x70, 0x72, 0x73, 0x74, 0x75,
        None, 0x78, 0x79, 0x7C, 0x7D,
        0x80, 0x81, 0x84,
    ))
    if gba is not None
}
_TRIGGER = {4: 0, 9: 1, 14: 2, 19: 3}


class GbaPsg:
    """Feed GBA MMIO stores in time order. The writer accepts dmg(t, reg, value)."""

    def __init__(self, writer):
        self.writer = writer
        self.triggers = 0
        self.channel_triggers = [0] * 4
        self.warnings = set()
        self._regs = bytearray(23)
        self._ratio = 0
        self._banks = [bytearray(16), bytearray(16)]
        self._loaded = None
        self._pending = []
        self._last = {}

    def _send(self, t, reg, value):
        # Length, envelope and key-on writes can have side effects even when
        # their data is unchanged.
        if reg in (0, 3, 8, 10, 12, 13, 18, 20, 21, 22):
            if self._last.get(reg) == value:
                return
            self._last[reg] = value
        if self.triggers:
            self.writer.dmg(t, reg, value)
        else:
            self._pending.append((reg, value))

    def _wave(self, t):
        # GBA exposes the bank opposite the one selected for playback.
        # DMG only has a single bank, writable with the wave channel off.
        control = self._regs[10]
        bank = (control >> 6) & 1
        data = bytes(self._banks[bank])
        if control & 0x20:
            self.warnings.add("64-sample PSG wave reduced to 32 samples")
            pairs = data + self._banks[bank ^ 1]
            points = [((b >> 4) + (b & 15) + 1) // 2 for b in pairs]
            data = bytes((x << 4) | y for x, y in zip(points[::2], points[1::2]))
        if self._regs[12] & 0x80:
            # GBA's forced 75% level has no NR32 code on the DMG.
            scale = [(3 * n + 9) // 4 for n in range(16)]
            data = bytes(scale[b >> 4] << 4 | scale[b & 15] for b in data)
        if data != self._loaded:
            restart = self._last.get(10) == 0x80
            self._send(t, 10, 0)
            for i, byte in enumerate(data):
                self._send(t, 0x20 + i, byte)
            self._loaded = data
            self._send(t, 10, 0x80)
            if restart:
                self._pitch(t, 0x80)
        self._send(t, 10, 0x80)

    def _pitch(self, t, trigger):
        freq = self._regs[13] | ((self._regs[14] & 7) << 8)
        if self._regs[10] & 0x20:
            freq = max(0, 2 * freq - 2048)
        self._send(t, 13, freq & 255)
        self._send(t, 14, trigger | (self._regs[14] & 0x40) | (freq >> 8))

    def _volume(self, t):
        shift = 2 - min(self._ratio, 2)
        value = self._regs[20]
        left, right = ((value >> 4) & 7) >> shift, (value & 7) >> shift
        self._send(t, 20, (left << 4) | right)

    def _byte(self, t, offset, value):
        if 0x90 <= offset <= 0x9F:
            bank = (self._regs[10] >> 6) & 1
            self._banks[bank ^ 1][offset - 0x90] = value
            return
        if offset == 0x82:
            self._ratio = value & 3
            if self._regs[22]:
                self._volume(t)
            return
        reg = _REG.get(offset)
        if reg is None:
            return
        if reg == 22:
            value &= 0x80
            if not value:
                self._regs[:] = bytes(23)
                self._pending.clear()
                self._last.clear()
            self._regs[22] = value
            self._send(t, 22, value)
            return
        if not self._regs[22]:
            return

        old = self._regs[reg]
        self._regs[reg] = value
        if reg in _TRIGGER and value & 0x80:
            self._regs[reg] &= 0x7F
            channel = _TRIGGER[reg]
            # MP2K initializes and silences the two pulse channels and noise
            # by triggering a zero-volume envelope with step period zero.
            env = self._regs[reg - 2]
            audible = self._regs[10] & 0x80 if channel == 2 else env >= 9
            if audible:
                if not self.triggers:
                    for addr, data in self._pending:
                        self.writer.dmg(t, addr, data)
                    self._pending.clear()
                self.channel_triggers[channel] += 1
                self.triggers += 1
        if reg == 20:
            self._volume(t)
        elif reg == 10 and value & 0x80:
            self._wave(t)
        elif reg == 10:
            self._send(t, 10, 0)
        elif reg == 12:
            if (old ^ value) & 0x80 and self._regs[10] & 0x80:
                self._wave(t)
            self._send(t, 12, 0x20 if value & 0x80 else value & 0x60)
        elif reg == 14:
            self._pitch(t, value & 0x80)
        elif reg != 13 or not self._regs[10] & 0x20:
            self._send(t, reg, value)

    def write(self, t, address, size, value):
        """Translate a little-endian store. Direct Sound and bias are ignored."""
        for i in range(size):
            self._byte(t, address - 0x04000000 + i, (value >> (8 * i)) & 255)
